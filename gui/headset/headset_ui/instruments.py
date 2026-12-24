"""Instruments: BatteryRing, LinkBadge, LadderFader, SidetoneReadout, EqGroup,
ColorWheel, HexField, RgbReadout, Swatches, Readout, CountLabel, and the shared
ChromaState. All painted from tokens; none of them performs hardware I/O.

Contract: the user-facing signals (`changed`, `released`, `chosen`, `committed`,
`clicked`) fire on user input only. `set_*` methods are silent and tween, so a value
arriving from the headset never echoes back as a write.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import (
    QBrush, QColor, QConicalGradient, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QSizePolicy, QWidget

from . import fx, theme
from .icons import draw_icon
from .kit import AL_C, AL_L, AL_R, Chip, ColorTween, FrameClock, Tween, chamfer, draw_text, panel_path, skewed
from .theme import (
    ACCENT, ACCENT_HI, ACCENT_LO, AMBER, CARD_HOVER, DUR, DUR_FAST, DUR_SLOW, HAIR, HAIR_STRONG,
    INSET, RAISED, RED, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc,
)


def _pen(color, w, cap=Qt.PenCapStyle.RoundCap) -> QPen:
    pen = QPen(QColor(color), w)
    pen.setCapStyle(cap)
    return pen


# ═════════════════════════════ shared colour state ═════════════════════════════


class ChromaState(QObject):
    """The one Chroma colour. The hero glow, the wheel, the hex field, the edge
    lights and the swatches all read it, so they cannot disagree. `to()` eases
    (a swatch, a value from the headset); `jump()` follows a drag exactly."""

    changed = pyqtSignal()

    def __init__(self, parent=None, color: str = "#44d62c"):
        super().__init__(parent)
        self._ct = ColorTween(self, color, DUR_SLOW)
        self._ct.changed.connect(self.changed)

    def hex(self) -> str:
        return self._ct.hex()

    def target(self) -> str:
        return self._ct.target_hex()

    def qcolor(self) -> QColor:
        return self._ct.qcolor()

    def hsv(self):
        return self._ct.hsv()

    def ui(self) -> str:
        """The colour as an interface edge light (never darker than a dim edge)."""
        return fx.ui_tint(self.hex())

    def to(self, color: str):
        if fx.normalize_hex(color):
            self._ct.to(fx.normalize_hex(color))

    def jump(self, color: str):
        if fx.normalize_hex(color):
            self._ct.jump(fx.normalize_hex(color))
            self.changed.emit()


# ═════════════════════════════ battery ═════════════════════════════


class BatteryRing(QWidget):
    """Charge ring. The arc tweens to each reading; while charging, one bright
    segment travels the filled arc (live state, so it may loop)."""

    def __init__(self, size: int = 56, parent=None):
        super().__init__(parent)
        self._pct = Tween(self, 0.0, 700)
        self._known = False
        self._charging = False
        self._phase = 0.0
        self._flash = Tween(self, 0.0, 520)
        self.setFixedSize(size, size)

    def set_battery(self, pct, charging: bool):
        if pct is None:
            return self.set_unknown()
        first = not self._known
        self._known = True
        changed = bool(charging) != self._charging
        self._charging = bool(charging)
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

    def state(self) -> str:
        return fx.battery_state(self._pct.target if self._known else None, self._charging)

    def _sync_clock(self):
        clock = FrameClock.instance()
        if self._charging and self.isVisible():
            clock.subscribe(self._tick, 40)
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
        box = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        state = self.state()
        col = QColor({"ok": ACCENT, "charging": ACCENT_HI, "warn": AMBER, "low": RED}.get(state, TEXT_FAINT))
        p.setPen(_pen(HAIR_STRONG if state in ("ok", "unknown") else mix(HAIR_STRONG, col, 0.25), w))
        p.drawArc(box, 0, 360 * 16)
        if not self._known:
            draw_text(p, QRectF(self.rect()), "—", theme.font("display", s * 0.32, theme.W_BOLD), TEXT_FAINT, AL_C)
            return
        v = self._pct.value
        frac = v / 100.0
        span = int(-frac * 360 * 16)
        k = fx.pulse(self._flash.value) if self._flash.value < 1.0 else 0.0
        p.setPen(_pen(qc(col, int(46 + 90 * k)), w + 5))
        p.drawArc(box, 90 * 16, span)
        p.setPen(_pen(col, w))
        p.drawArc(box, 90 * 16, span)
        if self._charging and frac > 0.02:
            seg = min(frac * 360, 70.0)
            head = frac * 360 * self._phase
            start = 90 - max(0.0, head - seg)
            length = min(head, frac * 360) - max(0.0, head - seg)
            if length > 0:
                p.setPen(_pen(qc("#ffffff", 200), w * 0.45))
                p.drawArc(box, int(start * 16), int(-length * 16))
        draw_text(p, QRectF(0, c.y() - s * 0.27, self.width(), s * 0.42), str(int(round(v))),
                  theme.font("display", s * 0.34, theme.W_BOLD), TEXT, AL_C)
        if self._charging:
            draw_icon(p, "bolt", QRectF(c.x() - 5, c.y() + s * 0.13, 10, 10), ACCENT_HI, 1.6)
        else:
            draw_text(p, QRectF(0, c.y() + s * 0.1, self.width(), s * 0.2), "%",
                      theme.font("mono", max(8, s * 0.15), theme.W_REG), TEXT_FAINT, AL_C)


# ═════════════════════════════ link badge ═════════════════════════════


class LinkBadge(Chip):
    """2.4 GHz (accent) / Bluetooth (blue) / no link. A Chip, so a change of link
    plays the one-shot halo."""

    def __init__(self, parent=None):
        super().__init__("No link", "neutral", False, parent)
        self._link = None

    def set_link(self, kind):
        if kind == self._link:
            return
        self._link = kind
        if kind == "wireless":
            self.set("2.4 GHz", "accent", True)
        elif kind == "bluetooth":
            self.set("Bluetooth", "info", True)
        else:
            self.set("No link", "neutral", False)

    def link(self):
        return self._link


# ═════════════════════════════ numbers ═════════════════════════════


class CountLabel(QWidget):
    """Big display numerals that tween between integers (programmatic changes);
    `jump()` follows a drag exactly."""

    def __init__(self, value: int = 0, px: float = 38, color: str = TEXT, suffix: str = "", parent=None):
        super().__init__(parent)
        self._t = Tween(self, float(value), DUR)
        self._px = px
        self._color = QColor(color)
        self._suffix = suffix
        self._font = theme.font("display", px, theme.W_BOLD)
        self._sfont = theme.font("mono", max(9, px * 0.3), theme.W_MED)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_value(self, v: float, animate: bool = True):
        if animate and self.isVisible():
            self._t.to(float(v))
        else:
            self._t.jump(float(v))

    def set_color(self, color):
        self._color = QColor(color)
        self.update()

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font)
        w = fm.horizontalAdvance("100") + 4
        if self._suffix:
            w += 4 + QFontMetrics(self._sfont).horizontalAdvance(self._suffix)
        return QSize(w, fm.height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event):
        p = QPainter(self)
        txt = str(int(round(self._t.value)))
        draw_text(p, QRectF(0, 0, self.width(), self.height()), txt, self._font, self._color, AL_L)
        if self._suffix:
            x = QFontMetrics(self._font).horizontalAdvance(txt) + 4
            draw_text(p, QRectF(x, 0, self.width() - x, self.height() - 6), self._suffix, self._sfont,
                      TEXT_FAINT, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)


# ═════════════════════════════ sidetone ladder ═════════════════════════════


class LadderFader(QWidget):
    """A segmented level control. It shows the level you SET (0..100), not live
    microphone input, and says so in the page. `changed(int)` while dragging,
    `released()` when the user lets go (hardware writes wait for it)."""

    changed = pyqtSignal(int)
    released = pyqtSignal()

    N = 24
    H = 44
    SKEW = 5.0

    def __init__(self, level: int = 0, parent=None):
        super().__init__(parent)
        self._val = int(level)
        self._pos = Tween(self, level / 100.0, DUR_FAST)
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._dim = Tween(self, 0.0, DUR)
        self._down = False
        self._commit = QTimer(self)
        self._commit.setSingleShot(True)
        self._commit.setInterval(350)
        self._commit.timeout.connect(self.released)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.H + 28)

    # ── model ──
    def value(self) -> int:
        return self._val

    def set_level(self, v: int, animate: bool = True):
        """Silent. Ignored while the user is dragging."""
        v = int(fx.clamp(round(v), 0, 100))
        if self._down:
            return
        self._val = v
        if animate and self.isVisible():
            self._pos.to(v / 100.0)
        else:
            self._pos.jump(v / 100.0)
        self.update()

    def set_dimmed(self, dimmed: bool):
        """Sidetone off: the ladder stays adjustable but reads as inactive."""
        self._dim.to(1.0 if dimmed else 0.0)

    def _user_set(self, v: int):
        v = int(fx.clamp(round(v), 0, 100))
        if v != self._val:
            self._val = v
            self.changed.emit(v)
        self._pos.jump(v / 100.0)
        self.update()

    def _track(self) -> QRectF:
        return QRectF(2, 8, self.width() - 4, self.H)

    def _value_at(self, x) -> int:
        t = self._track()
        return int(round(fx.clamp((x - t.left()) / max(1.0, t.width()), 0.0, 1.0) * 100))

    # ── input ──
    def enterEvent(self, e):
        self._hover.to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self._down:
            self._hover.to(0.0)
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._commit.stop()
            self._down = True
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._user_set(self._value_at(e.position().x()))

    def mouseMoveEvent(self, e):
        if self._down:
            self._user_set(self._value_at(e.position().x()))

    def mouseReleaseEvent(self, e):
        if self._down and e.button() == Qt.MouseButton.LeftButton:
            self._down = False
            if not self.underMouse():
                self._hover.to(0.0)
            self.update()
            self.released.emit()

    def _nudge(self, d: int):
        self._user_set(self._val + d)
        self._commit.start()

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self._nudge(-1)
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self._nudge(1)
        elif k == Qt.Key.Key_PageDown:
            self._nudge(-10)
        elif k == Qt.Key.Key_PageUp:
            self._nudge(10)
        elif k == Qt.Key.Key_Home:
            self._nudge(-100)
        elif k == Qt.Key.Key_End:
            self._nudge(100)
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, e):
        if self.isEnabled():
            self._nudge(2 if e.angleDelta().y() > 0 else -2)
            e.accept()

    # ── paint ──
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        en = self.isEnabled()
        if not en:
            p.setOpacity(0.45)
        t = self._track()
        h, dim = self._hover.value, self._dim.value
        n = self.N
        gap = 3.0
        sw = (t.width() - gap * (n - 1) - self.SKEW) / n
        fills = fx.ladder_fill(self._pos.value, n)
        peak = max((i for i, f in enumerate(fills) if f > 0.02), default=-1)
        for i in range(n):
            x = t.left() + i * (sw + gap)
            frac_i = i / (n - 1)
            seg = QRectF(x, t.top(), sw + self.SKEW, t.height())
            path = skewed(seg, self.SKEW)
            lit = fills[i]
            base = mix(ACCENT_LO, ACCENT_HI, frac_i)
            col = mix(base, HAIR_STRONG, 0.55 * dim)
            p.setPen(QPen(mix(HAIR, mix(HAIR_STRONG, TEXT_FAINT, h), 0.6), 1.0))
            p.setBrush(QColor(INSET))
            p.drawPath(path)
            if lit > 0.02:
                if en and i == peak:                   # the leading segment carries a soft bloom
                    p.setPen(Qt.PenStyle.NoPen)
                    for grow, a in ((5.0, 12), (3.0, 20), (1.5, 30)):
                        p.setBrush(qc(mix(col, ACCENT_HI, 0.3), int((a + 10 * h) * lit * (1.0 - 0.7 * dim))))
                        p.drawPath(skewed(seg.adjusted(-grow, -grow, grow, grow), self.SKEW))
                g = QLinearGradient(0, seg.top(), 0, seg.bottom())
                g.setColorAt(0.0, mix(INSET, mix(col, "#ffffff", 0.22), lit))
                g.setColorAt(1.0, mix(INSET, col, lit))
                p.setPen(QPen(mix(INSET, col, lit), 1.0))
                p.setBrush(QBrush(g))
                p.drawPath(path)
        # focus ring on the whole strip
        if self.hasFocus() and en:
            p.setPen(QPen(qc(ACCENT_HI, 150), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(panel_path(t.adjusted(-3, -4, 3, 4), 7))
        # scale ticks under the ladder: 0 / 50 / 100
        f = theme.font("mono", 9.5, theme.W_REG)
        for frac, label, al in ((0.0, "0", AL_L), (0.5, "50", AL_C), (1.0, "100", AL_R)):
            x = t.left() + self.SKEW / 2 + frac * (t.width() - self.SKEW)
            r = QRectF(x - 20 if al is AL_C else x if al is AL_L else x - 40, t.bottom() + 3,
                       40, 14)
            draw_text(p, r, label, f, TEXT_FAINT, al)


class SidetoneReadout(QWidget):
    """Compact, clickable sidetone state for the telemetry rail: a 10-segment
    ladder and ON/OFF + level."""

    clicked = pyqtSignal()
    N = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self._on = False
        self._level = Tween(self, 0.0, DUR)
        self._known = True
        self._hover = Tween(self, 0.0, DUR_FAST)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedSize(150, 40)

    def set_state(self, on: bool, level: int):
        self._on = on
        if self.isVisible():
            self._level.to(level / 100.0)
        else:
            self._level.jump(level / 100.0)
        self.update()

    def enterEvent(self, e):
        self._hover.to(1.0)

    def leaveEvent(self, e):
        self._hover.to(0.0)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self._hover.value
        fills = fx.ladder_fill(self._level.value, self.N)
        sw, gap, y, hh = 10.0, 3.0, 22.0, 12.0
        for i in range(self.N):
            seg = QRectF(2 + i * (sw + gap), y, sw, hh)
            path = skewed(seg, 3.0)
            p.setPen(QPen(QColor(HAIR_STRONG if h < 0.5 else TEXT_FAINT), 1.0))
            p.setBrush(QColor(INSET))
            p.drawPath(path)
            if fills[i] > 0.02:
                col = mix(ACCENT_LO, ACCENT_HI, i / (self.N - 1)) if self._on else QColor(TEXT_FAINT)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(mix(INSET, col, fills[i]))
                p.drawPath(path)
        f = theme.font("mono", 10.5, theme.W_SEMI, 0.8)
        label = f"{'ON' if self._on else 'OFF'}  {int(round(self._level.value * 100))}"
        draw_text(p, QRectF(2, 2, self.width() - 4, 16), label, f,
                  ACCENT_HI if self._on else mix(TEXT_DIM, TEXT, h), AL_L)


# ═════════════════════════════ EQ tiles ═════════════════════════════


class EqGroup(QWidget):
    """Four sound-profile tiles (2x2). One selection frame glides between them.
    The curve glyphs are illustrative shapes, labelled as such by the page; they
    are not measured responses. Arrow keys select like a radio group."""

    chosen = pyqtSignal(str)

    TILE_H = 86
    GAP = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self._modes = list(fx.EQ_MODES)
        self._cur = 1
        self._known = False
        self._fx = Tween(self, 1.0, DUR)
        self._fy = Tween(self, 0.0, DUR)
        self._hov = [Tween(self, 0.0, DUR_FAST) for _ in self._modes]
        self._sel = [Tween(self, 0.0, DUR) for _ in self._modes]
        self._hover = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.TILE_H * 2 + self.GAP + 6)

    def current(self) -> str:
        return self._modes[self._cur]

    def _cell(self, i):
        return i % 2, i // 2

    def _rect(self, cx: float, cy: float) -> QRectF:
        w = (self.width() - 4 - self.GAP) / 2.0
        return QRectF(2 + cx * (w + self.GAP), 2 + cy * (self.TILE_H + self.GAP), w, self.TILE_H)

    def set_mode(self, mode: str, animate: bool = True):
        """Silent."""
        if mode not in self._modes:
            return
        i = self._modes.index(mode)
        first = not self._known
        self._known = True
        self._cur = i
        cx, cy = self._cell(i)
        if animate and not first and self.isVisible():
            self._fx.to(cx)
            self._fy.to(cy)
        else:
            self._fx.jump(cx)
            self._fy.jump(cy)
        for j, t in enumerate(self._sel):
            t.to(1.0 if j == i else 0.0) if (animate and self.isVisible()) else t.jump(1.0 if j == i else 0.0)
        self.update()

    def _choose(self, i: int):
        if i == self._cur and self._known:
            return
        self.set_mode(self._modes[i])
        self.chosen.emit(self._modes[i])

    def _at(self, pos) -> int:
        for i in range(4):
            if self._rect(*self._cell(i)).contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self._at(e.position())
        if i != self._hover:
            if self._hover >= 0:
                self._hov[self._hover].to(0.0)
            if i >= 0:
                self._hov[i].to(1.0)
            self._hover = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, e):
        if self._hover >= 0:
            self._hov[self._hover].to(0.0)
        self._hover = -1

    def mousePressEvent(self, e):
        i = self._at(e.position())
        if e.button() == Qt.MouseButton.LeftButton and i >= 0 and self.isEnabled():
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._choose(i)

    def keyPressEvent(self, e):
        cx, cy = self._cell(self._cur)
        k = e.key()
        if k == Qt.Key.Key_Left:
            cx = max(0, cx - 1)
        elif k == Qt.Key.Key_Right:
            cx = min(1, cx + 1)
        elif k == Qt.Key.Key_Up:
            cy = max(0, cy - 1)
        elif k == Qt.Key.Key_Down:
            cy = min(1, cy + 1)
        else:
            return super().keyPressEvent(e)
        self._choose(cy * 2 + cx)

    def _glyph(self, p: QPainter, r: QRectF, mode: str, k: float, h: float):
        """Illustrative curve: area + line through nine points."""
        vals = fx.eq_curve(mode)
        pts = [QPointF(r.left() + r.width() * i / (len(vals) - 1), r.bottom() - r.height() * v)
               for i, v in enumerate(vals)]
        line = QPainterPath(pts[0])
        for a, b in zip(pts, pts[1:]):                  # smooth: cubic through midpoints
            mx = (a.x() + b.x()) / 2
            line.cubicTo(QPointF(mx, a.y()), QPointF(mx, b.y()), b)
        area = QPainterPath(line)
        area.lineTo(r.right(), r.bottom())
        area.lineTo(r.left(), r.bottom())
        area.closeSubpath()
        col = mix(mix(TEXT_FAINT, TEXT_DIM, h), ACCENT, k)
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        g.setColorAt(0.0, qc(col, int(52 + 40 * k)))
        g.setColorAt(1.0, qc(col, 0))
        p.fillPath(area, QBrush(g))
        if k > 0.02:
            p.setPen(_pen(qc(ACCENT, int(60 * k)), 5.0))
            p.drawPath(line)
        p.setPen(_pen(mix(col, ACCENT_HI, 0.5 * k), 1.8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(line)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        en = self.isEnabled()
        if not en:
            p.setOpacity(0.45)
        lf = theme.font("display", 20, theme.W_SEMI, 1.0)
        bf = theme.font("body", 11.5, theme.W_REG)
        for i, mode in enumerate(self._modes):
            r = self._rect(*self._cell(i))
            h, k = self._hov[i].value, self._sel[i].value
            path = panel_path(r, 12)
            g = QLinearGradient(0, r.top(), 0, r.bottom())
            g.setColorAt(0.0, mix(theme.CARD_TOP, CARD_HOVER, h))
            g.setColorAt(1.0, mix(theme.CARD, CARD_HOVER, h * 0.6))
            p.setPen(QPen(mix(HAIR, HAIR_STRONG, max(h, k)), 1.0))
            p.setBrush(QBrush(g))
            p.drawPath(path)
            inner = r.adjusted(15, 12, -15, -11)
            draw_text(p, QRectF(inner.left(), inner.top() - 4, inner.width() * 0.60, 26),
                      fx.EQ_LABELS[mode].upper(), lf, mix(TEXT_DIM, TEXT, max(h, k)), AL_L)
            draw_text(p, QRectF(inner.left(), inner.bottom() - 15, inner.width(), 15), fx.EQ_BLURB[mode],
                      bf, mix(TEXT_FAINT, TEXT_DIM, max(h, k)), AL_L)
            self._glyph(p, QRectF(inner.right() - inner.width() * 0.38, inner.top() + 1,
                                  inner.width() * 0.38, 32), mode, k, h)
        # the gliding frame
        if self._known:
            fr = self._rect(self._fx.value, self._fy.value)
            path = panel_path(fr, 12)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(qc(ACCENT, 46), 7.0))
            p.drawPath(path)
            p.setPen(QPen(QColor(ACCENT_HI), 1.6))
            p.drawPath(path)
            wash = QLinearGradient(fr.left(), fr.top(), fr.left(), fr.bottom())
            wash.setColorAt(0.0, qc(ACCENT, 26))
            wash.setColorAt(1.0, qc(ACCENT, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.fillPath(path, QBrush(wash))
        if self.hasFocus() and en:
            fr = self._rect(*self._cell(self._cur)).adjusted(-3, -3, 3, 3)
            p.setPen(QPen(qc(ACCENT_HI, 130), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(panel_path(fr, 14))


# ═════════════════════════════ colour wheel ═════════════════════════════


class ColorWheel(QWidget):
    """Hue ring + saturation/value square. Drives `ChromaState` directly while
    the user drags, so the hero follows frame by frame. Keyboard: left/right =
    hue, up/down = brightness, PgUp/PgDn = saturation (shift = bigger steps)."""

    changed = pyqtSignal(str)          # hex, continuous
    released = pyqtSignal(str)         # hex, once at the end of an interaction

    RING = 20.0

    def __init__(self, state: ChromaState, size: int = 232, parent=None):
        super().__init__(parent)
        self._state = state
        self._hsv = list(fx.hex_hsv(state.hex()))
        self._mode = None
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._commit = QTimer(self)
        self._commit.setSingleShot(True)
        self._commit.setInterval(350)
        self._commit.timeout.connect(self._emit_release)
        self.setFixedSize(size, size)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        state.changed.connect(self._follow)

    # ── geometry ──
    def _center(self) -> QPointF:
        return QPointF(self.width() / 2, self.height() / 2)

    def _outer(self) -> float:
        return min(self.width(), self.height()) / 2 - 7

    def _square(self) -> QRectF:
        half = (self._outer() - self.RING - 9) * 0.70
        c = self._center()
        return QRectF(c.x() - half, c.y() - half, 2 * half, 2 * half)

    # ── state ──
    def _follow(self):
        """The shared colour changed. If it was not us, track it (animated)."""
        mine = fx.hsv_hex(*self._hsv)
        now = self._state.hex()
        if now != mine:
            self._hsv = list(self._state.hsv())
        self.update()

    def _push(self, final: bool = False):
        hx = fx.hsv_hex(*self._hsv)
        self._state.jump(hx)
        self.changed.emit(hx)
        if final:
            self._emit_release()

    def _emit_release(self):
        self.released.emit(fx.hsv_hex(*self._hsv))

    # ── input ──
    def _region(self, pos: QPointF):
        c = self._center()
        d = math.hypot(pos.x() - c.x(), pos.y() - c.y())
        R = self._outer()
        if R - self.RING - 7 <= d <= R + 6:
            return "hue"
        if self._square().adjusted(-6, -6, 6, 6).contains(pos):
            return "sv"
        return None

    def _apply(self, pos: QPointF):
        if self._mode == "hue":
            c = self._center()
            ang = math.degrees(math.atan2(pos.x() - c.x(), -(pos.y() - c.y()))) % 360.0
            self._hsv[0] = ang
        elif self._mode == "sv":
            sq = self._square()
            self._hsv[1] = fx.clamp((pos.x() - sq.left()) / sq.width(), 0.0, 1.0)
            self._hsv[2] = fx.clamp(1.0 - (pos.y() - sq.top()) / sq.height(), 0.0, 1.0)
        self._push()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._mode = self._region(e.position())
            if self._mode:
                self._commit.stop()
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self._hover.to(1.0)
                self._apply(e.position())

    def mouseMoveEvent(self, e):
        if self._mode:
            self._apply(e.position())
        else:
            self.setCursor(Qt.CursorShape.CrossCursor if self._region(e.position()) else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self._mode and e.button() == Qt.MouseButton.LeftButton:
            self._mode = None
            self._hover.to(0.0)
            self._emit_release()

    def keyPressEvent(self, e):
        big = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        k = e.key()
        dh, dv, ds = (10.0 if big else 2.0), (0.10 if big else 0.02), (0.10 if big else 0.02)
        if k == Qt.Key.Key_Left:
            self._hsv[0] = (self._hsv[0] - dh) % 360.0
        elif k == Qt.Key.Key_Right:
            self._hsv[0] = (self._hsv[0] + dh) % 360.0
        elif k == Qt.Key.Key_Up:
            self._hsv[2] = fx.clamp(self._hsv[2] + dv, 0.0, 1.0)
        elif k == Qt.Key.Key_Down:
            self._hsv[2] = fx.clamp(self._hsv[2] - dv, 0.0, 1.0)
        elif k == Qt.Key.Key_PageUp:
            self._hsv[1] = fx.clamp(self._hsv[1] + ds, 0.0, 1.0)
        elif k == Qt.Key.Key_PageDown:
            self._hsv[1] = fx.clamp(self._hsv[1] - ds, 0.0, 1.0)
        else:
            return super().keyPressEvent(e)
        self._push()
        self._commit.start()

    # ── paint ──
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        en = self.isEnabled()
        if not en:
            p.setOpacity(0.5)
        c, R = self._center(), self._outer()
        h, s, v = self._hsv
        cur = QColor(fx.hsv_hex(h, s, v))
        k = self._hover.value
        # the wheel wears its own colour: a soft halo
        glow = QRadialGradient(c, R + 14)
        glow.setColorAt(0.70, qc(cur, int(34 + 30 * k)))
        glow.setColorAt(1.0, qc(cur, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(c, R + 14, R + 14)
        # hue ring (hue grows clockwise from the top)
        cone = QConicalGradient(c, 90.0)
        for i in range(0, 7):
            t = i / 6.0
            cone.setColorAt(t, QColor(fx.hsv_hex((1.0 - t) * 360.0, 1.0, 1.0)))
        ring = QPainterPath()
        ring.addEllipse(c, R, R)
        ring.addEllipse(c, R - self.RING, R - self.RING)
        ring.setFillRule(Qt.FillRule.OddEvenFill)
        p.setBrush(QBrush(cone))
        p.setPen(QPen(QColor(INSET), 1.0))
        p.drawPath(ring)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(qc("#000000", 90), 1.0))
        p.drawEllipse(c, R - self.RING - 0.5, R - self.RING - 0.5)
        # SV square
        sq = self._square()
        sp = panel_path(sq, 10)
        base = QColor(fx.hsv_hex(h, 1.0, 1.0))
        gx = QLinearGradient(sq.left(), 0, sq.right(), 0)
        gx.setColorAt(0.0, QColor("#ffffff"))
        gx.setColorAt(1.0, base)
        p.fillPath(sp, QBrush(gx))
        gy = QLinearGradient(0, sq.top(), 0, sq.bottom())
        gy.setColorAt(0.0, qc("#000000", 0))
        gy.setColorAt(1.0, QColor("#000000"))
        p.fillPath(sp, QBrush(gy))
        p.setPen(QPen(mix(HAIR_STRONG, cur, 0.35), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(sp)
        # handles
        ang = math.radians(h)
        rr = R - self.RING / 2
        hp = QPointF(c.x() + rr * math.sin(ang), c.y() - rr * math.cos(ang))
        self._handle(p, hp, QColor(fx.hsv_hex(h, 1.0, 1.0)), 9.5 + 1.5 * k)
        sp_pt = QPointF(sq.left() + s * sq.width(), sq.top() + (1.0 - v) * sq.height())
        self._handle(p, sp_pt, cur, 8.0 + 1.5 * k)
        if self.hasFocus() and en and not self._mode:
            p.setPen(QPen(qc(ACCENT_HI, 130), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, R + 4, R + 4)

    @staticmethod
    def _handle(p: QPainter, c: QPointF, fill: QColor, r: float):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc("#000000", 110))
        p.drawEllipse(QPointF(c.x(), c.y() + 1.4), r + 1.2, r + 1.2)
        p.setPen(QPen(QColor("#ffffff"), 2.2))
        p.setBrush(fill)
        p.drawEllipse(c, r - 1.1, r - 1.1)


# ═════════════════════════════ hex field ═════════════════════════════


class HexField(QWidget):
    """Painted hex input (no stock line edit). Typing a complete colour applies it
    at once; Enter accepts 3 or 6 digits; Esc or leaving reverts an incomplete
    entry. Ctrl+V pastes. The caret is static, by design (nothing blinks)."""

    committed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = "44D62C"
        self._sel = False
        self._color = QColor(ACCENT)
        self._focus = Tween(self, 0.0, DUR_FAST)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedSize(150, 40)
        self._f = theme.font("mono", 16, theme.W_SEMI, 1.2)
        self._cf = theme.font("mono", 9.5, theme.W_MED, 1.0)

    def set_color(self, hex_color: str):
        """Silent. Does not disturb an entry in progress."""
        h = fx.normalize_hex(hex_color)
        if not h:
            return
        self._color = QColor(h)
        if not self.hasFocus():
            self._text = h[1:].upper()
            self._sel = False
        self.update()

    def text(self) -> str:
        return "#" + self._text

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self._focus.to(1.0)
        if e.reason() != Qt.FocusReason.MouseFocusReason:
            self._sel = True
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self._focus.to(0.0)
        self._revert()

    def mousePressEvent(self, e):
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._sel = True
        self.update()

    def _revert(self):
        self._text = fx.rgb_hex(self._color.red(), self._color.green(), self._color.blue())[1:].upper()
        self._sel = False
        self.update()

    def _try_apply(self, accept_short: bool = False) -> bool:
        t = self._text
        if len(t) == 6 or (accept_short and len(t) == 3):
            h = fx.normalize_hex(t)
            if h:
                self._color = QColor(h)
                self._text = h[1:].upper()
                self.committed.emit(h)
                return True
        return False

    def keyPressEvent(self, e):
        k, txt = e.key(), e.text()
        ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self._try_apply(True):
                self._revert()
            self._sel = False
        elif k == Qt.Key.Key_Escape:
            self._revert()
        elif ctrl and k == Qt.Key.Key_A:
            self._sel = True
        elif ctrl and k == Qt.Key.Key_V:
            pasted = "".join(ch for ch in QApplication.clipboard().text() if ch in "0123456789abcdefABCDEF")[:6]
            if pasted:
                self._text, self._sel = pasted.upper(), False
                self._try_apply(len(pasted) == 3)
        elif k == Qt.Key.Key_Backspace:
            self._text = "" if self._sel else self._text[:-1]
            self._sel = False
        elif txt and txt in "0123456789abcdefABCDEF" and not ctrl:
            if self._sel:
                self._text, self._sel = "", False
            if len(self._text) < 6:
                self._text += txt.upper()
                self._try_apply()
        else:
            return super().keyPressEvent(e)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = self._focus.value
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        path = panel_path(r, 8)
        if f > 0.02:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(self._color, int(56 * f)))
            p.drawPath(panel_path(r.adjusted(-2.5, -2.5, 2.5, 2.5), 10))
        p.setPen(QPen(mix(HAIR_STRONG, ACCENT_HI, f), 1.0))
        p.setBrush(QColor(INSET))
        p.drawPath(path)
        chip = QRectF(r.left() + 9, r.center().y() - 8, 16, 16)
        p.setPen(QPen(qc("#ffffff", 60), 1.0))
        p.setBrush(self._color)
        p.drawPath(chamfer(chip, tl=4, br=4))
        tx = chip.right() + 10
        full = "#" + self._text
        fm = QFontMetrics(self._f)
        tw = fm.horizontalAdvance(full)
        if self._sel and self.hasFocus():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(ACCENT, 70))
            p.drawRect(QRectF(tx - 2, r.center().y() - 10, tw + 4, 20))
        draw_text(p, QRectF(tx, r.top(), r.width(), r.height()), full, self._f,
                  TEXT if len(self._text) in (3, 6) or not self.hasFocus() else AMBER, AL_L)
        if self.hasFocus() and not self._sel:
            p.setPen(QPen(QColor(ACCENT_HI), 1.4))
            p.drawLine(QPointF(tx + tw + 2, r.center().y() - 9), QPointF(tx + tw + 2, r.center().y() + 9))


class RgbReadout(QWidget):
    """R / G / B as three small painted cells (values follow the shared colour)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rgb = (68, 214, 44)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(40)

    def set_color(self, hex_color: str):
        h = fx.normalize_hex(hex_color)
        if h and fx.hex_rgb(h) != self._rgb:
            self._rgb = fx.hex_rgb(h)
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        gap = 6.0
        w = (self.width() - 2 * gap) / 3.0
        nf = theme.font("mono", 14, theme.W_SEMI)
        lf = theme.font("mono", 9.5, theme.W_BOLD, 1.0)
        for i, (name, v) in enumerate(zip("RGB", self._rgb)):
            r = QRectF(i * (w + gap), 3, w, self.height() - 6)
            p.setPen(QPen(QColor(HAIR_STRONG), 1.0))
            p.setBrush(QColor(INSET))
            p.drawPath(panel_path(r, 6))
            draw_text(p, QRectF(r.left() + 9, r.top(), 14, r.height()), name, lf, TEXT_FAINT, AL_L)
            draw_text(p, QRectF(r.left() + 22, r.top(), r.width() - 30, r.height()), f"{v:3d}", nf, TEXT, AL_R)


# ═════════════════════════════ swatches ═════════════════════════════

PRESET_COLORS = ("#44d62c", "#18e0d0", "#2f7bff", "#7b5cff", "#ff3fd0", "#ff3b3b", "#ff8a1f",
                 "#ffd23f", "#f2f6ff")


class Swatches(QWidget):
    """A row of preset colour chips. The one matching the shared colour wears a
    selection frame."""

    chosen = pyqtSignal(str)

    def __init__(self, size: int = 36, gap: int = 6, colors=PRESET_COLORS, parent=None):
        super().__init__(parent)
        self._colors = list(colors)
        self._s, self._gap = size, gap
        self._cur = ""
        self._hov = [Tween(self, 0.0, DUR_FAST) for _ in self._colors]
        self._sel = [Tween(self, 0.0, DUR) for _ in self._colors]
        self._hover = -1
        self._fade = 1.0
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedSize(len(self._colors) * (size + gap) - gap + 8, size + 8)

    def set_fade(self, v: float):
        """Fade the row out in place (it keeps its space); once mostly gone it
        stops taking the mouse and the keyboard."""
        v = max(0.0, min(1.0, float(v)))
        if abs(v - self._fade) < 1e-3:
            return
        self._fade = v
        shown = v >= 0.5
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not shown)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if shown else Qt.FocusPolicy.NoFocus)
        self.update()

    def set_current(self, hex_color: str):
        h = fx.normalize_hex(hex_color) or ""
        if h == self._cur:
            return
        self._cur = h
        for i, c in enumerate(self._colors):
            self._sel[i].to(1.0 if c == h else 0.0)

    def _rect(self, i) -> QRectF:
        return QRectF(4 + i * (self._s + self._gap), 4, self._s, self._s)

    def _at(self, pos) -> int:
        return next((i for i in range(len(self._colors)) if self._rect(i).adjusted(-2, -2, 2, 2).contains(pos)), -1)

    def mouseMoveEvent(self, e):
        i = self._at(e.position())
        if i != self._hover:
            if self._hover >= 0:
                self._hov[self._hover].to(0.0)
            if i >= 0:
                self._hov[i].to(1.0)
            self._hover = i

    def leaveEvent(self, e):
        if self._hover >= 0:
            self._hov[self._hover].to(0.0)
        self._hover = -1

    def mousePressEvent(self, e):
        i = self._at(e.position())
        if e.button() == Qt.MouseButton.LeftButton and i >= 0 and self.isEnabled():
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.chosen.emit(self._colors[i])

    def keyPressEvent(self, e):
        n = len(self._colors)
        cur = self._colors.index(self._cur) if self._cur in self._colors else -1
        if e.key() in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self.chosen.emit(self._colors[(cur + 1) % n])
        elif e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self.chosen.emit(self._colors[(cur - 1) % n])
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        if self._fade < 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._fade * (1.0 if self.isEnabled() else 0.45))
        cut = max(4.0, self._s * 0.22)
        for i, c in enumerate(self._colors):
            r = self._rect(i)
            h, k = self._hov[i].value, self._sel[i].value
            rr = r.adjusted(-1.5 * h, -1.5 * h, 1.5 * h, 1.5 * h)
            if k > 0.02:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc(c, int(70 * k)))
                p.drawPath(panel_path(rr.adjusted(-4, -4, 4, 4), cut + 3))
            g = QLinearGradient(0, rr.top(), 0, rr.bottom())
            g.setColorAt(0.0, mix(c, "#ffffff", 0.16))
            g.setColorAt(1.0, mix(c, "#000000", 0.22))
            p.setPen(QPen(mix(qc("#000000", 120), "#ffffff", 0.25 * h), 1.0))
            p.setBrush(QBrush(g))
            p.drawPath(panel_path(rr, cut))
            if k > 0.02:
                p.setPen(QPen(qc("#ffffff", int(235 * k)), 1.6))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(panel_path(rr.adjusted(-3.5, -3.5, 3.5, 3.5), cut + 3))
        if self.hasFocus():
            p.setPen(QPen(qc(ACCENT_HI, 130), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))


# ═════════════════════════════ hero readout ═════════════════════════════


class Readout(QWidget):
    """A small clickable readout under the hero: caption + value."""

    clicked = pyqtSignal()

    def __init__(self, caption: str, value: str = "—", parent=None):
        super().__init__(parent)
        self._cap, self._val, self._kind = caption.upper(), value, "neutral"
        self._hover = Tween(self, 0.0, DUR_FAST)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(50)
        self._cf = theme.font("mono", 9.5, theme.W_MED, 1.0)
        self._vf = theme.font("display", 18, theme.W_SEMI, 0.6)

    def set_value(self, value: str, kind: str = "neutral"):
        if value != self._val or kind != self._kind:
            self._val, self._kind = value, kind
            self.update()

    def enterEvent(self, e):
        self._hover.to(1.0)

    def leaveEvent(self, e):
        self._hover.to(0.0)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self._hover.value
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = panel_path(r, 8)
        p.setPen(QPen(mix(HAIR, mix(HAIR_STRONG, ACCENT_LO, 0.6), h), 1.0))
        p.setBrush(mix(INSET, RAISED, h * 0.8))
        p.drawPath(path)
        draw_text(p, QRectF(r.left() + 12, r.top() + 6, r.width() - 20, 13), self._cap, self._cf,
                  mix(TEXT_FAINT, TEXT_DIM, h), AL_L)
        col = {"ok": ACCENT_HI, "accent": ACCENT_HI, "dim": TEXT_FAINT, "warn": AMBER, "bad": RED}.get(self._kind, TEXT)
        fm = QFontMetrics(self._vf)
        draw_text(p, QRectF(r.left() + 12, r.top() + 19, r.width() - 20, 22),
                  fm.elidedText(self._val.upper(), Qt.TextElideMode.ElideRight, int(r.width() - 22)),
                  self._vf, col, AL_L)
        if self.hasFocus():
            p.setPen(QPen(qc(ACCENT_HI, 140), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(panel_path(r.adjusted(-2, -2, 2, 2), 9))
