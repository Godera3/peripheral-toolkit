"""Telemetry instruments, all painted from tokens: BatteryRing, DpiGauge,
MiniDial, PresetChips, ModeBadge, DpiStepper.

Values arrive from daemon signals and always tween to their new state; user
input is reported through signals and never writes anything itself.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QSizePolicy, QWidget

from . import fx, theme
from .icons import draw_icon
from .kit import AL_C, FrameClock, Stepper, Tween, draw_text
from .theme import (
    ACCENT, ACCENT_HI, ACCENT_LO, AMBER, BG_DEEP, CARD_HOVER, DUR, DUR_FAST, DUR_SLOW, HAIR,
    HAIR_STRONG, INSET, RAISED, RED, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc,
)


def _arc(p: QPainter, cx, cy, r, f0, f1):
    """Draw the sub-arc of the 270° scale between fractions f0..f1."""
    a0, a1 = fx.arc_angle(f0), fx.arc_angle(f1)
    p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(round(a0 * 16)), int(round((a1 - a0) * 16)))


def _pen(color, w, cap=Qt.PenCapStyle.RoundCap) -> QPen:
    pen = QPen(QColor(color), w)
    pen.setCapStyle(cap)
    return pen


def _compact(dpi: int) -> str:
    return f"{dpi / 1000:g}k" if dpi >= 1000 else str(dpi)


# ═════════════════════════════ battery ═════════════════════════════


class BatteryRing(QWidget):
    """Charge ring. The fill tweens to each new reading; while charging, one
    bright segment travels the filled arc (live state, so it may loop)."""

    def __init__(self, size: int = 64, parent=None):
        super().__init__(parent)
        self._pct = Tween(self, 0.0, 700)
        self._charging = False
        self._known = False
        self._phase = 0.0
        self._flash = Tween(self, 0.0, 520)
        self.setFixedSize(size, size)

    def set_battery(self, pct: float, charging: bool):
        first = not self._known
        self._known = True
        changed = charging != self._charging
        self._charging = charging
        if first:
            self._pct.jump(0.0)
        self._pct.to(fx.clamp(pct, 0, 100))
        if changed and self.isVisible():
            self._flash.run_once(520, QEasingCurve.Type.OutCubic)
        self._sync_clock()
        self.update()

    def set_unknown(self):
        self._known = False
        self._charging = False
        self._sync_clock()
        self.update()

    def value(self) -> float:
        return self._pct.target

    def charging(self) -> bool:
        return self._charging

    def _sync_clock(self):
        clock = FrameClock.instance()
        if self._charging and self.isVisible():
            clock.subscribe(self._tick)
        else:
            clock.unsubscribe(self._tick)

    def _tick(self, dt):
        self._phase = (self._phase + dt / 2.4) % 1.0
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._sync_clock()

    def hideEvent(self, e):
        super().hideEvent(e)
        FrameClock.instance().unsubscribe(self._tick)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = min(self.width(), self.height())
        c = QPointF(self.width() / 2, self.height() / 2)
        w = max(4.0, s * 0.085)
        r = s / 2 - w / 2 - 2
        v = self._pct.value
        frac = v / 100.0
        state = fx.battery_state(self._pct.target, self._charging)
        col = {"ok": QColor(ACCENT), "charging": QColor(ACCENT_HI), "warn": QColor(AMBER),
               "bad": QColor(RED)}[state]
        box = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        p.setPen(_pen(HAIR_STRONG if state == "ok" else mix(HAIR_STRONG, col, 0.25), w))
        p.drawArc(box, 0, 360 * 16)
        if not self._known:
            draw_text(p, QRectF(self.rect()), "—", theme.font("display", s * 0.3, theme.W_BOLD),
                      TEXT_FAINT, AL_C)
            return
        span = int(-frac * 360 * 16)
        k = fx.pulse(self._flash.value) if self._flash.value < 1.0 else 0.0
        p.setPen(_pen(qc(col, int(46 + 90 * k)), w + 5))
        p.drawArc(box, 90 * 16, span)
        p.setPen(_pen(col, w))
        p.drawArc(box, 90 * 16, span)
        if self._charging and frac > 0.02:
            seg = min(frac * 360, 70.0)
            head = frac * 360 * self._phase * 1.0
            start = 90 - max(0.0, head - seg)
            end_deg = min(head, frac * 360)
            length = end_deg - max(0.0, head - seg)
            if length > 0:
                p.setPen(_pen(qc("#ffffff", 200), w * 0.45))
                p.drawArc(box, int(start * 16), int(-length * 16))
        # numerals
        pct = int(round(v))
        f = theme.font("display", s * 0.33, theme.W_BOLD)
        draw_text(p, QRectF(0, c.y() - s * 0.25, self.width(), s * 0.42), str(pct), f, TEXT, AL_C)
        if self._charging:
            draw_icon(p, "bolt", QRectF(c.x() - 5, c.y() + s * 0.13, 10, 10), ACCENT_HI, 1.6)
        else:
            draw_text(p, QRectF(0, c.y() + s * 0.1, self.width(), s * 0.2), "%",
                      theme.font("mono", max(8, s * 0.14), theme.W_REG), TEXT_FAINT, AL_C)


# ═════════════════════════════ DPI ═════════════════════════════


class _DpiScale:
    """Shared log-scale state: the tweened fraction + exact target."""

    def __init__(self, owner, lo=fx.DPI_MIN, hi=fx.DPI_MAX):
        self.lo, self.hi = lo, hi
        self.f = Tween(owner, 0.0, DUR_SLOW)
        self.target = lo
        self._owner = owner
        self._first = True

    def set(self, dpi: int, animate: bool = True):
        dpi = int(fx.clamp(dpi, self.lo, self.hi))
        self.target = dpi
        f = fx.dpi_to_frac(dpi, self.lo, self.hi)
        if self._first or not animate or not self._owner.isVisible():
            self.f.jump(f)
            self._first = False
        else:
            self.f.to(f)

    @property
    def shown(self) -> int:
        if not self.f.running():
            return self.target
        return fx.snap_dpi(fx.frac_to_dpi(self.f.value, self.lo, self.hi), 1, self.lo, self.hi)


class DpiGauge(QWidget):
    """Large 270° log-scale dial. Drag anywhere on it, click a preset marker,
    or use the arrow keys. `changed` streams while dragging (preview only);
    `committed` fires once on release / after a key press settles."""

    changed = pyqtSignal(int)
    committed = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scale = _DpiScale(self)
        self._presets: list[int] = []
        self._grab = Tween(self, 0.0, DUR_FAST)
        self._hover_marker = -1
        self._drag = False
        self._pulse = Tween(self, 0.0, 700)
        self._key_timer = QTimer(self)
        self._key_timer.setSingleShot(True)
        self._key_timer.setInterval(380)
        self._key_timer.timeout.connect(lambda: self.committed.emit(self._scale.target))
        self.setMinimumSize(232, 232)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(260, 260)

    # API
    def value(self) -> int:
        return self._scale.target

    def set_value(self, dpi: int):
        if self._drag:
            return
        if int(dpi) != self._scale.target and self.isVisible():
            self._pulse.run_once(700, QEasingCurve.Type.OutCubic)
        self._scale.set(dpi)
        self.update()

    def set_presets(self, presets):
        self._presets = list(presets)
        self.update()

    # geometry
    def _geom(self):
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2 + 4
        R = min(w, h) / 2 - 34
        return cx, cy, R

    def _marker_pos(self, dpi):
        cx, cy, R = self._geom()
        return fx.polar(cx, cy, R, fx.arc_angle(fx.dpi_to_frac(dpi)))

    def _marker_at(self, pos) -> int:
        for i, v in enumerate(self._presets):
            x, y = self._marker_pos(v)
            if (pos.x() - x) ** 2 + (pos.y() - y) ** 2 <= 11 ** 2:
                return i
        return -1

    def _set_from_xy(self, pos):
        cx, cy, _R = self._geom()
        frac = fx.frac_from_xy(cx, cy, pos.x(), pos.y())
        dpi = fx.snap_dpi(fx.frac_to_dpi(frac))
        if dpi != self._scale.target:
            self._scale.set(dpi, animate=False)
            self.changed.emit(dpi)
            self.update()

    # input
    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.isEnabled():
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        i = self._marker_at(e.position())
        if i >= 0:
            self._scale.set(self._presets[i])
            self.changed.emit(self._presets[i])
            self.committed.emit(self._presets[i])
            self.update()
            return
        self._drag = True
        self._grab.to(1.0)
        self._set_from_xy(e.position())

    def mouseMoveEvent(self, e):
        if self._drag:
            self._set_from_xy(e.position())
            return
        i = self._marker_at(e.position())
        if i != self._hover_marker:
            self._hover_marker = i
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = False
            self._grab.to(0.0)
            self.committed.emit(self._scale.target)

    def leaveEvent(self, e):
        self._hover_marker = -1
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        d = {Qt.Key.Key_Right: 1, Qt.Key.Key_Up: 1, Qt.Key.Key_Left: -1, Qt.Key.Key_Down: -1}.get(k)
        if d is None:
            return super().keyPressEvent(e)
        mult = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        v = self._scale.target
        for _ in range(mult):
            v = fx.step_dpi(v, d)
        self._scale.set(v)
        self.changed.emit(v)
        self._key_timer.start()
        self.update()

    def wheelEvent(self, e):
        if not self.isEnabled():
            return
        d = 1 if e.angleDelta().y() > 0 else -1
        v = fx.step_dpi(self._scale.target, d)
        self._scale.set(v)
        self.changed.emit(v)
        self._key_timer.start()
        e.accept()

    # paint
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.5)
        cx, cy, R = self._geom()
        f = self._scale.f.value
        grab = self._grab.value
        # instrument face
        face = QRadialGradient(QPointF(cx, cy - R * 0.25), R * 1.25)
        face.setColorAt(0.0, qc(CARD_HOVER, 255))
        face.setColorAt(1.0, qc(BG_DEEP, 255))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(face)
        p.drawEllipse(QPointF(cx, cy), R + 12, R + 12)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), R + 12, R + 12)
        p.drawEllipse(QPointF(cx, cy), R - 15, R - 15)
        # ticks: minor at the half-octave, major at the labelled octaves
        for v in fx.DPI_TICKS:
            fr = fx.dpi_to_frac(v)
            a = fx.arc_angle(fr)
            x0, y0 = fx.polar(cx, cy, R + 7, a)
            x1, y1 = fx.polar(cx, cy, R + 15, a)
            p.setPen(_pen(TEXT_DIM if fr <= f + 0.002 else TEXT_FAINT, 1.4))
            p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
            lx, ly = fx.polar(cx, cy, R + 27, a)
            draw_text(p, QRectF(lx - 24, ly - 8, 48, 16), _compact(v),
                      theme.font("mono", 9.5, theme.W_REG), TEXT_FAINT if fr > f + 0.002 else TEXT_DIM, AL_C)
            if v != fx.DPI_TICKS[-1]:
                nx = fx.dpi_to_frac(v * 1.4142)
                x2, y2 = fx.polar(cx, cy, R + 7, fx.arc_angle(nx))
                x3, y3 = fx.polar(cx, cy, R + 11, fx.arc_angle(nx))
                p.setPen(_pen(HAIR_STRONG, 1.0))
                p.drawLine(QPointF(x2, y2), QPointF(x3, y3))
        # track + glow + fill
        track = 9.0
        p.setPen(_pen(INSET, track + 3))
        _arc(p, cx, cy, R, 0.0, 1.0)
        p.setPen(_pen(HAIR, track))
        _arc(p, cx, cy, R, 0.0, 1.0)
        if f > 0.002:
            pk = fx.pulse(self._pulse.value) if self._pulse.value < 1.0 else 0.0
            p.setPen(_pen(qc(ACCENT, int(36 + 40 * grab + 70 * pk)), track + 12))
            _arc(p, cx, cy, R, 0.0, f)
            p.setPen(_pen(mix(ACCENT_LO, ACCENT, 0.6 + 0.4 * f), track))
            _arc(p, cx, cy, R, 0.0, f)
        # preset markers sit just inside the track
        for i, v in enumerate(self._presets):
            mx, my = self._marker_pos(v)
            on = abs(fx.dpi_to_frac(v) - f) < 0.004 and self._scale.target == v
            hot = i == self._hover_marker
            rad = 4.2 + (1.6 if hot else 0.0) + (1.0 if on else 0.0)
            p.setPen(QPen(QColor(BG_DEEP), 1.5))
            p.setBrush(QColor(ACCENT_HI) if on else mix(TEXT_FAINT, TEXT, 1.0 if hot else 0.35))
            p.drawEllipse(QPointF(mx, my), rad, rad)
        # knob
        kx, ky = fx.polar(cx, cy, R, fx.arc_angle(f))
        kr = 8.5 + 2.5 * grab
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(ACCENT, int(60 + 60 * grab)))
        p.drawEllipse(QPointF(kx, ky), kr + 6, kr + 6)
        p.setPen(QPen(QColor(ACCENT_HI), 2.0))
        p.setBrush(QColor(BG_DEEP))
        p.drawEllipse(QPointF(kx, ky), kr, kr)
        if self.hasFocus() and self.isEnabled():
            p.setPen(QPen(qc(ACCENT_HI, 140), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), R + 12, R + 12)
        # readout
        shown = self._scale.shown
        big = theme.font("display", R * 0.62, theme.W_BOLD)
        draw_text(p, QRectF(cx - R, cy - R * 0.46, 2 * R, R * 0.72), str(shown), big, TEXT, AL_C)
        draw_text(p, QRectF(cx - R, cy + R * 0.2, 2 * R, 18), "DPI",
                  theme.font("mono", 11, theme.W_MED, 3.0), TEXT_DIM, AL_C)
        idx = fx.nearest_preset(self._scale.target, self._presets)
        sub = f"PRESET {idx + 1} / {len(self._presets)}" if idx is not None else "CUSTOM"
        draw_text(p, QRectF(cx - R, cy + R * 0.2 + 20, 2 * R, 16), sub,
                  theme.font("mono", 9.5, theme.W_REG, 1.2), ACCENT if idx is not None else TEXT_FAINT, AL_C)
        for pos, txt in ((0.0, "100"), (1.0, "32k")):
            ex, ey = fx.polar(cx, cy, R, fx.arc_angle(pos))
            draw_text(p, QRectF(ex - 20, ey + 12, 40, 14), txt, theme.font("mono", 9, theme.W_REG),
                      TEXT_FAINT, AL_C)


class MiniDial(QWidget):
    """Rail-sized DPI readout: a thin 270° arc with the number inside."""

    def __init__(self, size: int = 76, parent=None):
        super().__init__(parent)
        self._scale = _DpiScale(self)
        self._flash = Tween(self, 0.0, 520)
        self.setFixedSize(size, size)

    def set_value(self, dpi: int):
        if int(dpi) != self._scale.target and self.isVisible():
            self._flash.run_once(520, QEasingCurve.Type.OutCubic)
        self._scale.set(dpi)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = min(self.width(), self.height())
        cx, cy = self.width() / 2, self.height() / 2
        R = s / 2 - 7
        f = self._scale.f.value
        k = fx.pulse(self._flash.value) if self._flash.value < 1.0 else 0.0
        p.setPen(_pen(HAIR_STRONG, 4))
        _arc(p, cx, cy, R, 0.0, 1.0)
        if not self.isEnabled():
            draw_text(p, QRectF(self.rect()), "—", theme.font("display", s * 0.3, theme.W_BOLD),
                      TEXT_FAINT, AL_C)
            return
        if f > 0.002:
            p.setPen(_pen(qc(ACCENT, int(40 + 90 * k)), 9))
            _arc(p, cx, cy, R, 0.0, f)
            p.setPen(_pen(ACCENT, 4))
            _arc(p, cx, cy, R, 0.0, f)
        kx, ky = fx.polar(cx, cy, R, fx.arc_angle(f))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT_HI))
        p.drawEllipse(QPointF(kx, ky), 3.2, 3.2)
        shown = self._scale.shown
        draw_text(p, QRectF(0, cy - s * 0.2, self.width(), s * 0.3), str(shown),
                  theme.font("display", s * 0.27 if shown < 10000 else s * 0.22, theme.W_BOLD), TEXT, AL_C)
        draw_text(p, QRectF(0, cy + s * 0.08, self.width(), 12), "DPI",
                  theme.font("mono", 8.5, theme.W_MED, 1.6), TEXT_FAINT, AL_C)


class PresetChips(QWidget):
    """Row of DPI preset pills. The active one is lit; a value that matches no
    preset lights none (it is a custom value)."""

    chosen = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._presets: list[int] = []
        self._value = -1
        self._on: list[Tween] = []
        self._hov: list[Tween] = []
        self._hover = -1
        self._font = theme.font("mono", 11.5, theme.W_MED, 0.3)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(32)

    def set_presets(self, presets):
        self._presets = [int(v) for v in presets]
        self._on = [Tween(self, 0.0, DUR) for _ in self._presets]
        self._hov = [Tween(self, 0.0, DUR_FAST) for _ in self._presets]
        self._apply_value(animate=False)
        self.updateGeometry()
        self.update()

    def set_value(self, dpi: int):
        self._value = int(dpi)
        self._apply_value(animate=self.isVisible())

    def _apply_value(self, animate=True):
        for i, v in enumerate(self._presets):
            tgt = 1.0 if v == self._value else 0.0
            if animate:
                self._on[i].to(tgt)
            else:
                self._on[i].jump(tgt)

    def _rects(self):
        n = len(self._presets)
        if not n:
            return []
        gap = 6.0
        w = (self.width() - gap * (n - 1)) / n
        return [QRectF(i * (w + gap), 1, w, self.height() - 2) for i in range(n)]

    def sizeHint(self) -> QSize:
        return QSize(max(1, len(self._presets)) * 64, 32)

    def minimumSizeHint(self) -> QSize:
        return QSize(max(1, len(self._presets)) * 41, 32)

    def _at(self, pos):
        for i, r in enumerate(self._rects()):
            if r.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self._at(e.position())
        if i != self._hover:
            if self._hover >= 0 and self._hover < len(self._hov):
                self._hov[self._hover].to(0.0)
            if i >= 0:
                self._hov[i].to(1.0)
            self._hover = i

    def leaveEvent(self, e):
        if 0 <= self._hover < len(self._hov):
            self._hov[self._hover].to(0.0)
        self._hover = -1

    def mousePressEvent(self, e):
        i = self._at(e.position())
        if i >= 0 and e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.chosen.emit(self._presets[i])

    def keyPressEvent(self, e):
        d = {Qt.Key.Key_Right: 1, Qt.Key.Key_Left: -1}.get(e.key())
        if d is None or not self._presets:
            return super().keyPressEvent(e)
        cur = fx.nearest_preset(self._value, self._presets)
        i = 0 if cur is None else int(fx.clamp(cur + d, 0, len(self._presets) - 1))
        self.chosen.emit(self._presets[i])

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.5)
        for i, r in enumerate(self._rects()):
            on, h = self._on[i].value, self._hov[i].value
            rad = r.height() / 2
            if on > 0.01:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc(ACCENT, int(44 * on)))
                p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), rad + 2, rad + 2)
            p.setPen(QPen(mix(mix(HAIR_STRONG, TEXT_FAINT, h), ACCENT, on), 1.0))
            p.setBrush(mix(mix(INSET, RAISED, h * 0.8), qc(ACCENT, 40), on))
            p.drawRoundedRect(r, rad, rad)
            draw_text(p, r, str(self._presets[i]), self._font, mix(mix(TEXT_DIM, TEXT, h), ACCENT_HI, on), AL_C)
        if self.hasFocus() and self.isEnabled() and self._presets:
            p.setPen(QPen(qc(ACCENT_HI, 150), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(-1, -1, 1, 1), 16, 16)


# ═════════════════════════════ mode ═════════════════════════════


class ModeBadge(QWidget):
    """ONBOARD | HOST capsule. The plate slides when the mode flips (daemon
    confirmation or user request); while a SetMode is in flight it shimmers."""

    requested = pyqtSignal(str)

    ITEMS = (("onboard", "ONBOARD"), ("host", "HOST"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pos = Tween(self, 0.0, 260)
        self._mode = None
        self._pending = False
        self._phase = 0.0
        self._halo = Tween(self, 0.0, 560)
        self._hover = -1
        self._font = theme.font("mono", 11, theme.W_SEMI, 1.2)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(188, 34)

    def mode(self):
        return self._mode

    def set_mode(self, mode: str):
        if mode == self._mode:
            return
        first = self._mode is None
        self._mode = mode
        tgt = 0.0 if mode == "onboard" else 1.0
        if first or not self.isVisible():
            self._pos.jump(tgt)
        else:
            self._pos.to(tgt)
            self._halo.run_once(560, QEasingCurve.Type.OutCubic)
        self.set_pending(False)
        self.update()

    def set_unknown(self):
        """No daemon, no mode: show neither side as selected."""
        self._mode = None
        self.set_pending(False)
        self.update()

    def set_pending(self, on: bool):
        if on == self._pending:
            return
        self._pending = on
        clock = FrameClock.instance()
        if on:
            clock.subscribe(self._tick)
        else:
            clock.unsubscribe(self._tick)
        self.update()

    def _tick(self, dt):
        self._phase = (self._phase + dt / 0.9) % 1.0
        self.update()

    def hideEvent(self, e):
        super().hideEvent(e)
        FrameClock.instance().unsubscribe(self._tick)

    def _cell(self, i) -> QRectF:
        w = (self.width() - 8) / 2
        return QRectF(4 + i * w, 4, w, self.height() - 8)

    def mouseMoveEvent(self, e):
        i = 0 if e.position().x() < self.width() / 2 else 1
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._pending or not self.isEnabled():
            return
        key = self.ITEMS[0 if e.position().x() < self.width() / 2 else 1][0]
        if key != self._mode:
            self.set_pending(True)
            self.requested.emit(key)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and not self._pending:
            self.set_pending(True)
            self.requested.emit("host" if self._mode == "onboard" else "onboard")
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        h = self._halo.value
        if 0.0 < h < 1.0:
            g = 2 + 8 * h
            p.setPen(QPen(qc(ACCENT, int(150 * fx.pulse(h))), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-g, -g, g, g), r.height() / 2 + g, r.height() / 2 + g)
        p.setPen(QPen(QColor(HAIR_STRONG if self.hasFocus() else HAIR), 1.0))
        p.setBrush(QColor(INSET))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        a, b = self._cell(0), self._cell(1)
        known = self._mode is not None
        if known:
            x = a.left() + (b.left() - a.left()) * self._pos.value
            plate = QRectF(x, a.top(), a.width(), a.height())
            alpha = 255 if not self._pending else int(150 + 90 * math.sin(self._phase * math.tau))
            grad = QLinearGradient(0, plate.top(), 0, plate.bottom())
            grad.setColorAt(0.0, qc(mix(ACCENT_HI, ACCENT, 0.45), alpha))
            grad.setColorAt(1.0, qc(mix(ACCENT, ACCENT_LO, 0.5), alpha))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(ACCENT, 50))
            p.drawRoundedRect(plate.adjusted(-2, -2, 2, 2), plate.height() / 2 + 2, plate.height() / 2 + 2)
            p.setBrush(grad)
            p.drawRoundedRect(plate, plate.height() / 2, plate.height() / 2)
        for i, (_key, label) in enumerate(self.ITEMS):
            cell = self._cell(i)
            under = max(0.0, 1.0 - abs(self._pos.value - i)) if known else 0.0
            col = mix(TEXT_DIM if i != self._hover else TEXT, theme.ACCENT_INK, under)
            draw_text(p, cell, label, self._font, col, AL_C)


# ═════════════════════════════ stepper ═════════════════════════════


class DpiStepper(Stepper):
    """Fine stepper whose click size grows with the value (50 → 100 → 200),
    so both 800 → 850 and 3200 → 25600 stay a few seconds apart."""

    def __init__(self, parent=None):
        super().__init__(fx.DPI_MIN, fx.DPI_MAX, 1600, "", parent)
        self.setFixedWidth(176)

    def _step(self, d):
        v = self._val
        for _ in range(abs(d)):
            v = fx.step_dpi(v, 1 if d > 0 else -1)
        self.setValue(v)
