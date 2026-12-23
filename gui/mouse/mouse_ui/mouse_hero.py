"""MouseHero: the interactive G Pro X Superlight 2 SE, seen from above.

The body is lit from its real dimensions (see shell.py); wheel, seams, side
buttons and the sensor x-ray are painted over it in the same millimetre space.
The five physical buttons highlight on hover and report clicks, the underglow
and sensor follow the active sensitivity, and the wheel spins with inertia.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, QSettings, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen,
    QRadialGradient, QTransform,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget

from . import fx, shell, theme
from .backend import ZONE_NAMES
from .kit import AL_C, AL_L, FrameClock, Tween, draw_text
from .theme import ACCENT, ACCENT_HI, ACCENT_LO, DUR, DUR_FAST, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc

BUTTONS = ("left", "right", "middle", "back", "forward")   # the physical ones
SENSOR = QPointF(0.0, 70.0)                                # mm
VIEW_W, VIEW_H = 68.0, 129.0                               # mm shown, side buttons included

# zone -> (anchor mm, side of the stage, label height mm)
CALLOUTS = {
    "left": (QPointF(-13.0, 21.0), "L", 13.0),
    "forward": (QPointF(-30.6, 48.0), "L", 43.0),
    "back": (QPointF(-30.4, 67.0), "L", 73.0),
    "middle": (QPointF(1.6, 19.0), "R", 13.0),
    "right": (QPointF(14.0, 37.0), "R", 41.0),
}
PRIORITY = ("middle", "back", "forward", "sensor", "left", "right")


def _rr(x, y, w, h, r) -> QPainterPath:
    p = QPainterPath()
    p.addRoundedRect(QRectF(x, y, w, h), r, r)
    return p


def _plate_edge() -> list:
    """Right edge of the main-button plate, nose to tail."""
    return [(shell.plate_half_at(y), y) for y in (13.0, 17, 22, 28, 34, 40, 46, 52)]


def _side_button(y0: float, y1: float, out: float = 0.95, inn: float = 3.1) -> QPainterPath:
    """A slim pill hugging the left flank between y0 and y1."""
    ys = [y0 + 1.4 + (y1 - y0 - 2.8) * k / 8 for k in range(9)]
    outer = [QPointF(-(shell.width_at(y) + out), y) for y in ys]
    inner = [QPointF(-(shell.width_at(y) - inn), y) for y in ys]
    path = QPainterPath(outer[0])
    for q in outer[1:]:
        path.lineTo(q)
    path.cubicTo(QPointF(outer[-1].x(), y1 + 0.5), QPointF(inner[-1].x(), y1 + 0.5), inner[-1])
    for q in reversed(inner[:-1]):
        path.lineTo(q)
    path.cubicTo(QPointF(inner[0].x(), y0 - 0.5), QPointF(outer[0].x(), y0 - 0.5), outer[0])
    path.closeSubpath()
    return path


def build_shapes() -> dict:
    body = shell.silhouette()
    edge = _plate_edge()
    clip = QPainterPath(QPointF(-40, -6))
    clip.lineTo(40, -6)
    clip.lineTo(40, 11)
    for x, y in edge:
        clip.lineTo(x, y)
    clip.quadTo(QPointF(24.3, shell.PLATE_END), QPointF(20.8, shell.PLATE_END))
    clip.lineTo(-20.8, shell.PLATE_END)
    clip.quadTo(QPointF(-24.3, shell.PLATE_END), QPointF(-edge[-1][0], edge[-1][1]))
    for x, y in reversed(edge[:-1]):
        clip.lineTo(-x, y)
    clip.lineTo(-40, 11)
    clip.closeSubpath()
    slot = _rr(-4.9, 14.2, 9.8, 20.8, 4.9)
    plate = body.intersected(clip).subtracted(slot)
    half = QPainterPath()
    half.addRect(QRectF(-45, -10, 44.65, 80))
    other = QPainterPath()
    other.addRect(QRectF(0.35, -10, 45, 80))
    sensor = QPainterPath()
    sensor.addEllipse(SENSOR, 6.5, 6.5)
    return {
        "body": body,
        "left": plate.intersected(half),
        "right": plate.intersected(other),
        "slot": slot,
        "wheel": _rr(-3.6, 15.3, 7.2, 18.6, 3.2),
        "middle": slot,
        "forward": _side_button(39.0, 56.5),
        "back": _side_button(58.0, 76.5),
        "sensor": sensor,
    }


class MouseHero(QWidget):
    zone_clicked = pyqtSignal(str)          # a BUTTONS key, or 'sensor'
    zone_hovered = pyqtSignal(str)          # '' when the pointer leaves every zone

    def __init__(self, parent=None):
        super().__init__(parent)
        self._shapes = build_shapes()
        self._hover = ""
        self._swatch_hover = ""
        self._selected = ""
        self._focus = "dpi"
        self._labels: dict[str, str] = {}
        zones = BUTTONS + ("sensor",)
        self._hot = {k: Tween(self, 0.0, DUR_FAST) for k in zones}
        self._sel = {k: Tween(self, 0.0, DUR) for k in zones}
        self._call = {k: Tween(self, 0.0, DUR) for k in BUTTONS}
        self._note = {"dpi": Tween(self, 1.0, DUR), "sensor": Tween(self, 0.0, DUR),
                      "profile": Tween(self, 0.0, DUR)}
        self._ruler = Tween(self, 1.0, DUR)
        self._heat = Tween(self, 0.5, 420)
        self._ripple = Tween(self, 1.0, 900)
        self._live = Tween(self, 0.0, 480)
        self._dpi = 0
        self._profile_text = ""
        self._wheel_angle = 0.0
        self._wheel_vel = 0.0
        self._clock_on = False
        self._settings = QSettings("logitech-mouse-control", "gui")
        finish = str(self._settings.value("finish", "black"))
        self._finish = finish if finish in shell.FINISHES else "black"
        self._body_cache = (None, None)
        self._floor = (shell.soft(self._shapes["body"], "#000000", 7.0),
                       shell.soft(self._shapes["body"], ACCENT, 11.0))
        shell.shaded(self._finish)           # pay the render once, before the window shows
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(300, 420)

    def sizeHint(self) -> QSize:
        return QSize(430, 560)

    # ───────────── state in ─────────────
    def set_connected(self, on: bool):
        self._live.to(1.0 if on else 0.0)

    def set_dpi(self, dpi: int):
        first = self._dpi == 0
        if dpi != self._dpi and not first and self.isVisible():
            self._ripple.run_once(900, QEasingCurve.Type.OutCubic)
            self.spin(220 if dpi > self._dpi else -220)
        self._dpi = int(dpi)
        self._heat.to(fx.dpi_heat(dpi))
        self.update()

    def set_button_labels(self, labels: dict):
        self._labels = dict(labels)
        self.update()

    def set_profile_text(self, text: str):
        self._profile_text = text
        self.update()

    def set_selected(self, key: str):
        key = key if key in BUTTONS else ""
        self._selected = key
        for k, t in self._sel.items():
            t.to(1.0 if k == key else 0.0)
        self._sync_callouts()

    def selected(self) -> str:
        return self._selected

    def set_focus_page(self, page: str):
        self._focus = page
        self._note["dpi"].to(1.0 if page == "dpi" else 0.0)
        self._note["sensor"].to(1.0 if page == "status" else 0.0)
        self._note["profile"].to(1.0 if page == "profiles" else 0.0)
        self._ruler.to(0.0 if page == "buttons" else 1.0)     # make room for the labels
        self._sync_callouts()

    def finish(self) -> str:
        return self._finish

    def set_finish(self, finish: str):
        if finish in shell.FINISHES and finish != self._finish:
            self._finish = finish
            self._settings.setValue("finish", finish)
            self.update()

    def spin(self, dps: float):
        self._wheel_vel = fx.clamp(self._wheel_vel + dps, -900, 900)
        self._clock(True)

    def _sync_callouts(self):
        for k, t in self._call.items():
            show = self._focus == "buttons" or k == self._hover or k == self._selected
            t.to(1.0 if show else 0.0)

    def _clock(self, on: bool):
        clock = FrameClock.instance()
        if on and not self._clock_on:
            clock.subscribe(self._tick)
            self._clock_on = True
        elif not on and self._clock_on:
            clock.unsubscribe(self._tick)
            self._clock_on = False

    def _tick(self, dt):
        self._wheel_angle, self._wheel_vel = fx.wheel_step(self._wheel_angle, self._wheel_vel, dt)
        if self._wheel_vel == 0.0:
            self._clock(False)
        self.update()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._clock(False)

    # ───────────── geometry ─────────────
    SIDE = 86          # px kept clear each side for callout text

    def _xf(self):
        """(millimetres -> widget transform, pixels per millimetre)."""
        w, h = self.width(), self.height()
        top, bot = 14, 44
        s = max(0.5, min((w - 2 * self.SIDE) / VIEW_W, (h - top - bot) / VIEW_H))
        t = QTransform()
        t.translate(w / 2, top + ((h - top - bot) - shell.LENGTH * s) / 2)
        t.scale(s, s)
        return t, s

    def _swatches(self):
        return [(k, QPointF(20.0 + 19.0 * i, self.height() - 17.0)) for i, k in enumerate(shell.FINISHES)]

    def _swatch_at(self, pos) -> str:
        return next((k for k, c in self._swatches()
                     if (pos.x() - c.x()) ** 2 + (pos.y() - c.y()) ** 2 <= 9 ** 2), "")

    def _zone_at(self, pos) -> str:
        inv, ok = self._xf()[0].inverted()
        if not ok:
            return ""
        q = inv.map(pos)
        for k in PRIORITY:
            path = self._shapes[k]
            # the side buttons are slivers: forgive a near miss
            if path.contains(q) or (k in ("back", "forward") and path.intersects(
                    QRectF(q.x() - 1.6, q.y() - 0.6, 3.2, 1.2))):
                return k
        return ""

    # ───────────── input ─────────────
    def mouseMoveEvent(self, e):
        swatch = self._swatch_at(e.position())
        z = "" if swatch else self._zone_at(e.position())
        if swatch != self._swatch_hover:
            self._swatch_hover = swatch
            self.update()
        self.setCursor(Qt.CursorShape.PointingHandCursor if (z or swatch) else Qt.CursorShape.ArrowCursor)
        if z != self._hover:
            self._hover = z
            for k, t in self._hot.items():
                t.to(1.0 if k == z else 0.0)
            self._sync_callouts()
            self.zone_hovered.emit(z)

    def leaveEvent(self, e):
        if self._swatch_hover:
            self._swatch_hover = ""
            self.update()
        if self._hover:
            self._hover = ""
            for t in self._hot.values():
                t.to(0.0)
            self._sync_callouts()
            self.zone_hovered.emit("")

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        swatch = self._swatch_at(e.position())
        if swatch:
            return self.set_finish(swatch)
        z = self._zone_at(e.position())
        if z:
            self.zone_clicked.emit(z)

    def wheelEvent(self, e):
        # visual only: scrolling over the mouse spins the wheel, nothing is written
        self.spin(e.angleDelta().y() / 120.0 * 300.0)
        e.accept()

    # ───────────── paint ─────────────
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t, s = self._xf()
        live = self._live.value
        self._paint_stage(p, t, s)
        self._paint_floor(p, t, live)
        self._paint_shell(p, t, s)
        p.setTransform(t)
        px = 1.0 / s
        self._paint_primaries(p, px)
        self._paint_seams(p, px)
        self._paint_wheel(p, px)
        for k in ("forward", "back"):
            self._paint_side_button(p, k, px)
        self._paint_sensor(p, px, live)
        p.resetTransform()
        self._paint_callouts(p, t)
        self._paint_swatches(p)
        if live < 0.99:
            self._paint_offline(p, 1.0 - live)

    def _paint_stage(self, p, t, s):
        centre = t.map(QPointF(0, 62))
        pool = QRadialGradient(centre, 88 * s)
        pool.setColorAt(0.0, qc("#1b222a", 210))
        pool.setColorAt(1.0, qc("#1b222a", 0))
        p.fillRect(self.rect(), QBrush(pool))
        a = self._ruler.value
        mono = theme.font("mono", 9, theme.W_REG, 0.6)
        y0, y1 = t.map(QPointF(0, 0)).y(), t.map(QPointF(0, 125)).y()
        yw = t.map(QPointF(0, 130)).y()
        xa, xb = t.map(QPointF(-31.75, 0)).x(), t.map(QPointF(31.75, 0)).x()
        p.setPen(QPen(qc(TEXT_FAINT, 130), 1.0))
        p.drawLine(QPointF(xa, yw), QPointF(xb, yw))
        for x in (xa, xb):
            p.drawLine(QPointF(x, yw - 4), QPointF(x, yw + 4))
        draw_text(p, QRectF((xa + xb) / 2 - 40, yw + 4, 80, 14), "63.5 mm", mono, TEXT_FAINT, AL_C)
        if a > 0.02:
            xr = self.width() - 12
            p.setPen(QPen(qc(TEXT_FAINT, int(130 * a)), 1.0))
            p.drawLine(QPointF(xr, y0), QPointF(xr, y1))
            for y in (y0, y1):
                p.drawLine(QPointF(xr - 4, y), QPointF(xr + 4, y))
            p.save()
            p.translate(xr - 7, y0 + (y1 - y0) * 0.24)
            p.rotate(-90)
            draw_text(p, QRectF(-40, -9, 80, 14), "125 mm", mono, qc(TEXT_FAINT, int(255 * a)), AL_C)
            p.restore()

    def _paint_floor(self, p, t, live):
        """Soft contact shadow and the DPI-driven glow under the body."""
        shadow, glow = self._floor
        pad = 16.0
        box = QRectF(-shell.X0 - pad, shell.Y0 - pad, shell.CW + 2 * pad, shell.CH + 2 * pad)
        heat = self._heat.value
        pulse = fx.pulse(self._ripple.value) if self._ripple.value < 1.0 else 0.0
        p.save()
        p.setTransform(t)
        p.setOpacity(min(1.0, (0.16 + 0.30 * heat + 0.3 * pulse) * live))
        p.drawImage(box, glow)
        p.setOpacity(0.85)
        p.drawImage(box.translated(2.6, 4.6), shadow)
        p.restore()

    def _paint_shell(self, p, t, s):
        dpr = self.devicePixelRatioF()
        key = (self._finish, round(s * dpr, 4))
        if self._body_cache[0] != key:
            img = shell.compose(self._finish, self._shapes["body"], s * dpr)
            img.setDevicePixelRatio(dpr)
            self._body_cache = (key, img)
        origin = t.map(QPointF(-shell.X0, shell.Y0))
        p.drawImage(origin, self._body_cache[1])

    def _paint_primaries(self, p, px):
        for k, cx in (("left", -12.0), ("right", 12.0)):
            h, sel = self._hot[k].value, self._sel[k].value
            a = max(0.65 * h, sel)
            if a < 0.01:
                continue
            path = self._shapes[k]
            g = QRadialGradient(QPointF(cx, 22), 36)
            g.setColorAt(0.0, qc(ACCENT, int(30 + 95 * a)))
            g.setColorAt(1.0, qc(ACCENT, int(18 * a)))
            p.fillPath(path, QBrush(g))
            p.strokePath(path, QPen(qc(ACCENT_HI, int(230 * a)), px * 1.5))

    def _paint_seams(self, p, px):
        fin = shell.FINISHES[self._finish]
        edge = _plate_edge()
        # plate outline: right shoulder, across the bottom, up the left
        seam = QPainterPath(QPointF(shell.width_at(12.6) - 0.3, 12.6))
        for x, y in edge:
            seam.lineTo(x, y)
        seam.quadTo(QPointF(24.3, shell.PLATE_END), QPointF(20.8, shell.PLATE_END))
        seam.lineTo(-20.8, shell.PLATE_END)
        seam.quadTo(QPointF(-24.3, shell.PLATE_END), QPointF(-edge[-1][0], edge[-1][1]))
        for x, y in reversed(edge[:-1]):
            seam.lineTo(-x, y)
        seam.lineTo(-(shell.width_at(12.6) - 0.3), 12.6)
        split = QPainterPath(QPointF(0, 0.25))
        split.lineTo(0, 14.4)
        split.moveTo(0, 34.8)
        split.lineTo(0, shell.PLATE_END)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for path, width in ((seam, 0.55), (split, 0.75)):
            p.setPen(QPen(QColor(*fin["lip"]), 0.34))
            p.drawPath(path.translated(0.42, 0.42))
            p.setPen(QPen(QColor(*fin["seam"]), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(path)

    def _paint_wheel(self, p, px):
        h, sel = self._hot["middle"].value, self._sel["middle"].value
        a = max(h, sel)
        slot, wheel = self._shapes["slot"], self._shapes["wheel"]
        fin = shell.FINISHES[self._finish]
        sr = slot.boundingRect()
        well = QLinearGradient(0, sr.top(), 0, sr.bottom())
        well.setColorAt(0.0, QColor("#020304"))
        well.setColorAt(0.5, QColor("#0b0d11"))
        well.setColorAt(1.0, QColor("#030405"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(well))
        p.drawPath(slot)
        p.strokePath(slot.translated(0.3, 0.4), QPen(QColor(*fin["lip"]), 0.3))
        p.strokePath(slot, QPen(QColor(*fin["seam"]), 0.6))
        r = wheel.boundingRect()
        tyre = QLinearGradient(r.left(), 0, r.right(), 0)
        tyre.setColorAt(0.0, QColor("#0b0d10"))
        tyre.setColorAt(0.34, mix("#565e69", ACCENT, 0.35 * a))
        tyre.setColorAt(0.62, mix("#353b44", ACCENT_HI, 0.2 * a))
        tyre.setColorAt(1.0, QColor("#08090c"))
        p.save()
        p.setClipPath(wheel)
        p.fillRect(r, QBrush(tyre))
        # tread: ridges on a turning cylinder, so they bunch up towards both ends
        cy, rad, step = r.center().y(), r.height() / 2, 15.0
        theta = -90.0 + (self._wheel_angle % step)
        while theta < 90.0:
            c, sn = math.cos(math.radians(theta)), math.sin(math.radians(theta))
            y = cy + rad * sn
            p.setPen(QPen(qc("#000000", int(70 + 165 * c)), 0.25 + 0.6 * c))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QPen(qc("#ffffff", int(62 * c)), 0.18 + 0.12 * c))
            p.drawLine(QPointF(r.left() + 0.7, y + 0.25 + 0.4 * c), QPointF(r.right() - 0.9, y + 0.25 + 0.4 * c))
            theta += step
        ends = QLinearGradient(0, r.top(), 0, r.bottom())
        ends.setColorAt(0.0, qc("#000000", 235))
        ends.setColorAt(0.28, qc("#000000", 0))
        ends.setColorAt(0.72, qc("#000000", 0))
        ends.setColorAt(1.0, qc("#000000", 235))
        p.fillRect(r, QBrush(ends))
        p.restore()
        if a > 0.01:
            p.strokePath(slot, QPen(qc(ACCENT, int(80 * a)), 2.2))
            p.strokePath(slot, QPen(qc(ACCENT_HI, int(240 * a)), px * 1.5))

    def _paint_side_button(self, p, key, px):
        path = self._shapes[key]
        fin = shell.FINISHES[self._finish]
        h, sel = self._hot[key].value, self._sel[key].value
        a = max(h, sel)
        r = path.boundingRect()
        hi, mid, lo = fin["side"]
        p.fillPath(path.translated(0.7, 0.55), qc("#000000", 105))       # it stands proud of the shell
        g = QLinearGradient(r.left(), 0, r.right(), 0)
        g.setColorAt(0.0, QColor(hi))
        g.setColorAt(0.42, QColor(mid))
        g.setColorAt(1.0, QColor(lo))
        p.fillPath(path, QBrush(g))
        along = QLinearGradient(0, r.top(), 0, r.bottom())
        along.setColorAt(0.0, qc("#ffffff", 34))
        along.setColorAt(0.4, qc("#ffffff", 0))
        along.setColorAt(1.0, qc("#000000", 70))
        p.fillPath(path, QBrush(along))
        p.strokePath(path, QPen(QColor(*fin["seam"]), 0.35))
        p.save()
        p.setClipRect(QRectF(r.left() - 1, r.top() + 1.5, r.width() * 0.55 + 1, r.height() - 3))
        p.strokePath(path.translated(0.45, 0), QPen(qc("#ffffff", 70), 0.3))
        p.restore()
        if a > 0.01:
            p.fillPath(path, qc(ACCENT, int(60 + 120 * a)))
            p.strokePath(path, QPen(qc(ACCENT, int(90 * a)), 2.4))
            p.strokePath(path, QPen(qc(ACCENT_HI, int(240 * a)), px * 1.5))

    def _paint_sensor(self, p, px, live):
        """X-ray of the sensor underneath; brighter and hotter with more DPI."""
        heat = self._heat.value
        h = self._hot["sensor"].value
        focus = max(self._note["dpi"].value, self._note["sensor"].value)
        k = (0.45 + 0.55 * max(focus, h)) * live
        # the bright accent disappears on a white shell; step down to the deep one there
        ink = ACCENT_LO if self._finish == "white" else ACCENT_HI
        glow = QRadialGradient(SENSOR, 10 + 9 * heat)
        glow.setColorAt(0.0, qc(ACCENT, int((70 + 110 * heat) * k)))
        glow.setColorAt(1.0, qc(ACCENT, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(SENSOR, 10 + 9 * heat, 10 + 9 * heat)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(qc(ink, int((90 + 110 * max(h, heat)) * k)), px * 1.2, Qt.PenStyle.DashLine))
        p.drawEllipse(SENSOR, 6.0, 6.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(ink, int(230 * k)))
        p.drawEllipse(SENSOR, 1.1 + 0.6 * heat, 1.1 + 0.6 * heat)
        r = self._ripple.value
        if r < 1.0:
            p.setBrush(Qt.BrushStyle.NoBrush)
            for base, grow, alpha in ((7.0, 19.0, 200), (4.0, 13.0, 120)):
                p.setPen(QPen(qc(ink, int(alpha * (1 - r) * live)), px * 1.6))
                p.drawEllipse(SENSOR, base + grow * r, base + grow * r)

    # ───────────── callouts ─────────────
    def _paint_callouts(self, p, t):
        live = self._live.value
        for key in BUTTONS:
            a = self._call[key].value * live
            if a >= 0.02:
                anchor, side, ly = CALLOUTS[key]
                hot = key == self._selected or key == self._hover
                self._callout(p, t, anchor, side, ly, ZONE_NAMES[key], self._labels.get(key, "—"), a, hot)
        dpi_hot = self._hover == "sensor"
        a = max(self._note["dpi"].value, 1.0 if dpi_hot and self._focus != "status" else 0.0) * live
        if a >= 0.02 and self._dpi:
            self._callout(p, t, SENSOR, "R", 74.0, "SENSOR", f"{self._dpi} DPI", a, True)
        a = self._note["sensor"].value * live
        if a >= 0.02:
            self._callout(p, t, SENSOR, "L", 92.0, "SENSOR", "HERO 2", a, False)
        a = self._note["profile"].value * live
        if a >= 0.02 and self._profile_text:
            self._callout(p, t, QPointF(0, 92), "R", 101.0, "PROFILE", self._profile_text, a, False)

    def _callout(self, p, t, anchor, side, label_mm, head, body, a, hot):
        width = self.SIDE - 8
        ap, ly = t.map(anchor), t.map(QPointF(0, label_mm)).y()
        left = side == "L"
        x_text = 6 if left else self.width() - 6 - width
        end = QPointF(x_text + width if left else x_text, ly)
        sgn = -1 if left else 1
        elbow = QPointF(ap.x() + sgn * abs(ly - ap.y()), ly)
        if sgn * (end.x() - elbow.x()) < 0:
            elbow = QPointF(end.x(), ly)
        col = ACCENT_HI if hot else TEXT_DIM
        for colour, w in ((qc("#000000", int(140 * a)), 3.0), (qc(col, int(190 * a)), 1.0)):
            p.setPen(QPen(colour, w))          # dark casing keeps the leader legible on a white shell
            p.drawLine(ap, elbow)
            p.drawLine(elbow, end)
        p.setPen(QPen(qc("#000000", int(180 * a)), 1.2))
        p.setBrush(qc(col, int(255 * a)))
        p.drawEllipse(ap, 3.0, 3.0)
        align = (Qt.AlignmentFlag.AlignRight if left else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
        draw_text(p, QRectF(x_text, ly - 31, width, 14), head.upper(),
                  theme.font("mono", 8.5, theme.W_MED, 1.1), qc(TEXT_FAINT, int(255 * a)), align)
        main = theme.font("body", 11.5, theme.W_SEMI)
        draw_text(p, QRectF(x_text, ly - 17, width, 16),
                  QFontMetrics(main).elidedText(body, Qt.TextElideMode.ElideRight, int(width)), main,
                  qc(TEXT if hot else mix(TEXT_DIM, TEXT, 0.55), int(255 * a)), align)

    def _paint_swatches(self, p):
        for k, c in self._swatches():
            on = k == self._finish
            if on:
                p.setPen(QPen(QColor(ACCENT_HI), 1.4))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(c, 8.5, 8.5)
            p.setPen(QPen(qc("#ffffff", 60), 1.0))
            p.setBrush(QColor(shell.FINISHES[k]["swatch"]))
            p.drawEllipse(c, 5.5, 5.5)
        if self._swatch_hover:
            draw_text(p, QRectF(20 + 19 * len(shell.FINISHES), self.height() - 25, 90, 16),
                      shell.FINISHES[self._swatch_hover]["label"].upper(),
                      theme.font("mono", 9, theme.W_MED, 1.1), TEXT_DIM, AL_L)

    def _paint_offline(self, p, k):
        p.fillRect(self.rect(), qc(theme.BG, int(150 * k)))
        draw_text(p, QRectF(0, self.height() / 2 - 12, self.width(), 24), "NO SIGNAL",
                  theme.font("mono", 12, theme.W_SEMI, 3.2), qc(TEXT_DIM, int(255 * k)), AL_C)
