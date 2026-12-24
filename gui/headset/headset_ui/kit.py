"""Widget kit — everything a user can see is painted here from design tokens
(theme.py) and stateless effects (fx.py): Label, Card, Chip, Button, Toggle,
ScrollArea, ToastHost, KeyValues, plus the Page base class. No stock Qt controls
are ever shown.

Signature geometry: restrained 45° chamfers. Panels, buttons, chips and tiles cut
the top-left and bottom-right corners; nothing else is ornamented.

Conventions: `Toggle.clicked(bool)` and the instruments' `changed` signals fire on
user input only; `setChecked` / `set_*` are silent, so a tween-in from a hardware
read never echoes back as a write.
"""

from __future__ import annotations

import time

from PyQt6.QtCore import (
    QAbstractAnimation, QEasingCurve, QObject, QPointF, QRect, QRectF, QSize, Qt,
    QTimer, QVariantAnimation, pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush, QColor, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
)
from PyQt6.QtWidgets import (
    QAbstractButton, QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from . import fx, theme
from .icons import draw_icon
from .theme import (
    ACCENT, ACCENT_HI, ACCENT_INK, ACCENT_LO, CARD, CARD_HOVER, CARD_TOP, CUT_M, CUT_S, DUR,
    DUR_FAST, DUR_SLOW, HAIR, HAIR_STRONG, INSET, RAISED, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc,
)

AL_C = Qt.AlignmentFlag.AlignCenter
AL_L = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
AL_R = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
AL_TL = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
_WRAP = int(Qt.TextFlag.TextWordWrap.value)


def _flags(align, wrap: bool = False) -> int:
    f = int(getattr(align, "value", align))
    return f | _WRAP if wrap else f


def draw_text(p: QPainter, rect, text, font, color, align=AL_L):
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QRectF(rect), _flags(align), text)


# ═════════════════════════════ geometry ═════════════════════════════


def chamfer(rect: QRectF, tl: float = 0.0, tr: float = 0.0, br: float = 0.0,
            bl: float = 0.0) -> QPainterPath:
    """Rectangle with 45° cuts on the chosen corners (clockwise polygon)."""
    x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
    pts = []
    pts += [(x0, y0 + tl), (x0 + tl, y0)] if tl else [(x0, y0)]
    pts += [(x1 - tr, y0), (x1, y0 + tr)] if tr else [(x1, y0)]
    pts += [(x1, y1 - br), (x1 - br, y1)] if br else [(x1, y1)]
    pts += [(x0 + bl, y1), (x0, y1 - bl)] if bl else [(x0, y1)]
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
    path.closeSubpath()
    return path


def panel_path(rect: QRectF, cut: float = CUT_M) -> QPainterPath:
    """The house shape: top-left and bottom-right cut."""
    return chamfer(rect, tl=cut, br=cut)


def skewed(rect: QRectF, skew: float) -> QPainterPath:
    """Parallelogram leaning right: the top edge is shifted by `skew` px."""
    x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x0 + skew, y0), QPointF(x1, y0),
                               QPointF(x1 - skew, y1), QPointF(x0, y1)]))
    path.closeSubpath()
    return path


def edge_gradient(x0, y0, x1, y1, color, alpha: int = 230) -> QLinearGradient:
    g = QLinearGradient(x0, y0, x1, y1)
    g.setColorAt(0.0, qc(color, alpha))
    g.setColorAt(1.0, qc(color, 0))
    return g


# ═════════════════════════════ motion primitives ═════════════════════════════


class Tween(QObject):
    """One animated float. `value` is what to paint; `to()` eases there
    (OutCubic, 150–250 ms), `jump()` snaps, `run_once()` plays a one-shot 0→1."""

    def __init__(self, owner: QObject, value: float = 0.0, duration: int = DUR,
                 on_change=None):
        super().__init__(owner)
        self._v = float(value)
        self._target = float(value)
        self._duration = duration
        self._a = None
        self._cb = on_change if on_change is not None else getattr(owner, "update", None)

    @property
    def value(self) -> float:
        return self._v

    @property
    def target(self) -> float:
        return self._target

    def running(self) -> bool:
        return self._a is not None and self._a.state() == QAbstractAnimation.State.Running

    def _fresh(self, duration: int) -> QVariantAnimation:
        if self._a is not None:
            self._a.stop()
            self._a.deleteLater()
        a = QVariantAnimation(self)
        a.setDuration(int(duration))
        a.setEasingCurve(QEasingCurve(theme.EASE))
        a.valueChanged.connect(self._on_value)
        self._a = a
        return a

    def _on_value(self, v):
        self._v = float(v)
        if self._cb is not None:
            self._cb()

    def to(self, target: float, duration: int = None):
        target = float(target)
        if abs(target - self._target) < 1e-6 and (abs(self._v - target) < 1e-4 or self.running()):
            return
        self._target = target
        a = self._fresh(self._duration if duration is None else duration)
        a.setStartValue(self._v)
        a.setEndValue(target)
        a.start()

    def jump(self, v: float):
        if self._a is not None:
            self._a.stop()
        self._v = self._target = float(v)
        if self._cb is not None:
            self._cb()

    def run_once(self, duration: int = 600, curve=QEasingCurve.Type.OutCubic):
        """Animate 0 -> 1 once (one-shot halos and sweeps)."""
        self._target = 1.0
        a = self._fresh(duration)
        a.setEasingCurve(QEasingCurve(curve))
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.start()


class ColorTween(QObject):
    """An animated colour. Eases through HSV with the hue taking the short way
    round, so red -> blue passes through magenta, never through green."""

    changed = pyqtSignal()

    def __init__(self, owner: QObject, color: str = "#44d62c", duration: int = DUR_SLOW):
        super().__init__(owner)
        self._a = fx.hex_hsv(color)
        self._b = self._a
        self._t = Tween(self, 1.0, duration, on_change=self.changed.emit)

    def _now(self):
        t = self._t.value
        (ha, sa, va), (hb, sb, vb) = self._a, self._b
        if sa < 0.02:
            ha = hb
        if sb < 0.02:
            hb = ha
        return fx.hue_lerp(ha, hb, t), fx.lerp(sa, sb, t), fx.lerp(va, vb, t)

    def hsv(self):
        return self._now()

    def hex(self) -> str:
        return fx.hsv_hex(*self._now())

    def qcolor(self) -> QColor:
        return QColor(self.hex())

    def target_hex(self) -> str:
        return fx.hsv_hex(*self._b)

    def to(self, color: str, duration: int = None):
        if fx.normalize_hex(color) is None:
            return
        self._a = self._now()
        self._b = fx.hex_hsv(color)
        self._t.jump(0.0)
        self._t.to(1.0, duration)

    def jump(self, color: str):
        self._a = self._b = fx.hex_hsv(color)
        self._t.jump(1.0)


class FrameClock(QObject):
    """One shared timer for the few widgets whose motion is live: the Chroma
    breathing and the charging pulse. It only runs while someone is subscribed;
    each subscriber asks for its own frame interval."""

    _inst = None

    @classmethod
    def instance(cls) -> "FrameClock":
        if cls._inst is None:
            cls._inst = FrameClock()
        return cls._inst

    def __init__(self):
        super().__init__()
        self._subs = {}                    # fn -> [interval_s, accumulated_s]
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._last = time.monotonic()

    def subscribe(self, fn, interval_ms: int = 33):
        self._subs[fn] = [interval_ms / 1000.0, 0.0]
        self._timer.setInterval(max(8, min(int(s[0] * 1000) for s in self._subs.values())))
        if not self._timer.isActive():
            self._last = time.monotonic()
            self._timer.start()

    def unsubscribe(self, fn):
        self._subs.pop(fn, None)
        if not self._subs:
            try:
                self._timer.stop()
            except RuntimeError:        # interpreter teardown: Qt already freed it
                pass

    def _tick(self):
        now = time.monotonic()
        dt = min(now - self._last, 0.25)
        self._last = now
        for fn, st in list(self._subs.items()):
            st[1] += dt
            if st[1] >= st[0] * 0.9:          # Qt's coarse timer may fire a little early
                acc, st[1] = st[1], 0.0
                try:
                    fn(acc)
                except RuntimeError:    # widget already deleted on the C++ side
                    self.unsubscribe(fn)


# ═════════════════════════════ text ═════════════════════════════

_LABEL_KINDS = {
    #            role,      px,  weight,       tracking, colour,     upper
    "title":   ("display", 34, theme.W_SEMI, 1.6, TEXT, True),
    "heading": ("display", 20, theme.W_SEMI, 0.6, TEXT, False),
    "value":   ("display", 34, theme.W_BOLD, 0.0, TEXT, False),
    "caption": ("body", 10.5, theme.W_BOLD, 1.7, TEXT_DIM, True),
    "body":    ("body", 13, theme.W_REG, 0.0, TEXT, False),
    "strong":  ("body", 13, theme.W_BOLD, 0.0, TEXT, False),
    "sub":     ("body", 12, theme.W_REG, 0.0, TEXT_DIM, False),
    "mono":    ("mono", 11.5, theme.W_REG, 0.0, TEXT_DIM, False),
    "micro":   ("mono", 10, theme.W_MED, 0.9, TEXT_FAINT, True),
}


class Label(QWidget):
    """Token-painted text. kind: title | heading | value | caption | body |
    strong | sub | mono | micro. Single-line labels elide; `wrap=True` wraps."""

    def __init__(self, text: str = "", kind: str = "body", color: str = None,
                 wrap: bool = False, align=None, parent=None):
        super().__init__(parent)
        role, px, weight, tracking, col, upper = _LABEL_KINDS[kind]
        self._upper = upper
        self._font = theme.font(role, px, weight, tracking)
        self._color = QColor(color or col)
        self._wrap = wrap
        self._align = align if align is not None else AL_L
        self._text = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Policy.Preferred,
                           QSizePolicy.Policy.Minimum if wrap else QSizePolicy.Policy.Fixed)
        self.setText(text)

    def setText(self, text):
        text = str(text).upper() if self._upper else str(text)
        if text == self._text:
            return
        self._text = text
        self.updateGeometry()
        self.update()

    def text(self) -> str:
        return self._text

    def set_color(self, color):
        self._color = QColor(color)
        self.update()

    def setAlignment(self, align):
        self._align = align
        self.update()

    def setWordWrap(self, wrap: bool):
        self._wrap = wrap
        self.updateGeometry()

    def hasHeightForWidth(self) -> bool:
        return self._wrap

    def heightForWidth(self, w: int) -> int:
        fm = QFontMetrics(self._font)
        return fm.boundingRect(QRect(0, 0, max(8, w), 10000), _flags(AL_TL, True), self._text).height() + 2

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font)
        if self._wrap:
            return QSize(260, self.heightForWidth(260))
        return QSize(fm.horizontalAdvance(self._text) + 2, fm.height() + 2)

    def minimumSizeHint(self) -> QSize:
        fm = QFontMetrics(self._font)
        return QSize(16 if not self._wrap else 40, fm.height() + 2 if not self._wrap else 12)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setFont(self._font)
        p.setPen(self._color)
        r = QRectF(self.rect())
        if self._wrap:
            p.drawText(r, _flags(self._align, True), self._text)
        else:
            fm = QFontMetrics(self._font)
            p.drawText(r, _flags(self._align), fm.elidedText(self._text, Qt.TextElideMode.ElideRight,
                                                              max(8, int(r.width()))))


# ═════════════════════════════ containers ═════════════════════════════


class Card(QWidget):
    """A console module: chamfered panel, top-lit, with an accent edge light on
    the top edge and the cut corner. `set_edge(colour)` retints the edge light
    (the hero wears the Chroma colour); `index` is the engraved channel number."""

    def __init__(self, title: str = "", index: str = "", parent=None, hero: bool = False,
                 pad=(18, 14, 18, 16)):
        super().__init__(parent)
        self._hero = hero
        self._edge_color = QColor(ACCENT)
        self._edge_k = 1.0
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(*pad)
        self._layout.setSpacing(10)
        self._head = None
        self.title_label = None
        if title:
            self._head = QHBoxLayout()
            self._head.setSpacing(10)
            if index:
                self._head.addWidget(Label(index, "micro", ACCENT_LO))
            self.title_label = Label(title, "caption")
            self._head.addWidget(self.title_label)
            self._head.addStretch(1)
            self._layout.addLayout(self._head)

    def body(self) -> QVBoxLayout:
        return self._layout

    def add_header_widget(self, w: QWidget):
        if self._head is not None:
            self._head.addWidget(w)

    def set_edge(self, color, strength: float = 1.0):
        self._edge_color = QColor(color)
        self._edge_k = strength
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        self.paint_chrome(p)
        p.end()

    def paint_chrome(self, p: QPainter):
        """The panel itself, into any painter that covers this widget's rect
        (the hero also draws it into its cached breathing frames)."""
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = panel_path(r)
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        g.setColorAt(0.0, QColor(CARD_TOP))
        g.setColorAt(1.0, QColor(CARD))
        p.fillPath(path, QBrush(g))
        p.setPen(QPen(QColor(HAIR_STRONG if self._hero else HAIR), 1.0))
        p.drawPath(path)
        k = self._edge_k
        col = self._edge_color
        w = r.width()
        # top edge light, running out from the chamfer; bottom edge from the other cut
        pen = QPen(QBrush(edge_gradient(r.left() + CUT_M, 0, r.left() + CUT_M + w * 0.34, 0, col, int(210 * k))), 1.6)
        p.setPen(pen)
        p.drawLine(QPointF(r.left() + CUT_M, r.top()), QPointF(r.left() + CUT_M + w * 0.34, r.top()))
        pen = QPen(QBrush(edge_gradient(r.right() - CUT_M, 0, r.right() - CUT_M - w * 0.22, 0, col, int(150 * k))), 1.6)
        p.setPen(pen)
        p.drawLine(QPointF(r.right() - CUT_M, r.bottom()), QPointF(r.right() - CUT_M - w * 0.22, r.bottom()))
        p.setPen(QPen(qc(col, int(120 * k)), 1.2))
        p.drawLine(QPointF(r.left(), r.top() + CUT_M), QPointF(r.left() + CUT_M, r.top()))
        p.drawLine(QPointF(r.right(), r.bottom() - CUT_M), QPointF(r.right() - CUT_M, r.bottom()))
        if self._hero:                       # engraved corner ticks on the two square corners
            p.setPen(QPen(QColor(HAIR_STRONG), 1.2))
            L, o = 9.0, 5.0
            for cx, cy, sx, sy in ((r.right() - o, r.top() + o, -1, 1), (r.left() + o, r.bottom() - o, 1, -1)):
                p.drawLine(QPointF(cx, cy), QPointF(cx + sx * L, cy))
                p.drawLine(QPointF(cx, cy), QPointF(cx, cy + sy * L))


class PageHeader(QWidget):
    """Display-type title + subtitle, with a slot on the right for chips."""

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = Label(title, "title")
        self.subtitle = Label(subtitle, "sub")
        col.addWidget(self.title)
        col.addWidget(self.subtitle)
        lay.addLayout(col, 1)
        self._right = QHBoxLayout()
        self._right.setSpacing(8)
        lay.addLayout(self._right)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def add_right(self, w: QWidget):
        self._right.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)


# ═════════════════════════════ chip / status ═════════════════════════════


class Chip(QWidget):
    """Chamfered readout. kind: neutral | ok | warn | bad | accent | info.
    Changing `kind` fires a one-shot halo."""

    M = 3

    def __init__(self, text: str = "", kind: str = "neutral", dot: bool = False, parent=None):
        super().__init__(parent)
        self._text = text
        self._kind = kind
        self._dot = dot
        self._pulse = Tween(self, 0.0, 520)
        self._font = theme.font("mono", 10.5, theme.W_SEMI, 0.8)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def set(self, text: str = None, kind: str = None, dot: bool = None):
        changed_kind = kind is not None and kind != self._kind
        if text is not None:
            self._text = text
        if kind is not None:
            self._kind = kind
        if dot is not None:
            self._dot = dot
        self.updateGeometry()
        if changed_kind and self.isVisible():
            self._pulse.run_once(520)
        self.update()

    def setText(self, text: str):
        self.set(text=text)

    def text(self) -> str:
        return self._text

    def kind(self) -> str:
        return self._kind

    def sizeHint(self) -> QSize:
        w = QFontMetrics(self._font).horizontalAdvance(self._text.upper()) + 24 + (12 if self._dot else 0)
        return QSize(w + 2 * self.M, 22 + 2 * self.M)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _colors(self):
        k = self._kind
        if k == "neutral":
            return QColor(TEXT_DIM), QColor(HAIR_STRONG), QColor(INSET), QColor(TEXT_DIM)
        if k == "accent":
            return QColor(ACCENT_HI), qc(ACCENT, 170), qc(ACCENT, 30), QColor(ACCENT)
        base = QColor(theme.state_color(k))
        return base, qc(base, 150), qc(base, 26), base

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        txt, border, fill, accent = self._colors()
        r = QRectF(self.rect()).adjusted(self.M, self.M, -self.M, -self.M)
        pk = self._pulse.value
        if 0.0 < pk < 1.0:
            env = fx.pulse(pk)
            grow = 1.0 + 4.0 * pk
            p.setPen(QPen(qc(accent, int(150 * env)), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(panel_path(r.adjusted(-grow, -grow, grow, grow), CUT_S + grow * 0.6))
        path = panel_path(r, CUT_S)
        p.setPen(QPen(border, 1.0))
        p.setBrush(fill)
        p.drawPath(path)
        x = r.left() + 11
        if self._dot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(x + 2.5, r.center().y()), 2.6, 2.6)
            x += 12
        draw_text(p, QRectF(x, r.top(), r.right() - x - 8, r.height()), self._text.upper(), self._font, txt, AL_L)


class StatusLight(QWidget):
    """Small status dot; `set_state(colour)` plays one expanding ring when the
    state changes. Never loops."""

    def __init__(self, color: str = TEXT_FAINT, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._ring = Tween(self, 0.0, 700)
        self.setFixedSize(18, 18)

    def set_state(self, color: str, flash: bool = True):
        c = QColor(color)
        if c != self._color:
            self._color = c
            if flash and self.isVisible():
                self._ring.run_once(700)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(9, 9)
        t = self._ring.value
        if 0.0 < t < 1.0:
            p.setPen(QPen(qc(self._color, int(160 * (1 - t))), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = 4 + 5 * t
            p.drawEllipse(c, r, r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(self._color, 50))
        p.drawEllipse(c, 6.5, 6.5)
        p.setBrush(self._color)
        p.drawEllipse(c, 3.4, 3.4)


# ═════════════════════════════ buttons + switches ═════════════════════════════


class Button(QAbstractButton):
    """kind: ghost | primary | quiet."""

    def __init__(self, text: str = "", kind: str = "ghost", icon: str = None, parent=None):
        super().__init__(parent)
        self.setText(text)
        self._kind = kind
        self._icon = icon
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._press = Tween(self, 0.0, 90)
        self._font = theme.font("display", 15, theme.W_SEMI, 1.1)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        w = QFontMetrics(self._font).horizontalAdvance(self.text().upper()) + 36
        if self._icon:
            w += 22
        return QSize(max(w, 72), 34)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def enterEvent(self, e):
        self._hover.to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover.to(0.0)
        self._press.to(0.0)
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        self._press.to(1.0)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._press.to(0.0)
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h, pr = self._hover.value, self._press.value
        en = self.isEnabled()
        r = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        r.translate(0, pr * 0.8)
        if not en:
            p.setOpacity(0.4)
        path = panel_path(r, CUT_S + 1)
        if self._kind == "primary":
            if h > 0.01 and en:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc(ACCENT, int(70 * h)))
                p.drawPath(panel_path(r.adjusted(-2.5, -2.5, 2.5, 2.5), CUT_S + 3))
            g = QLinearGradient(0, r.top(), 0, r.bottom())
            g.setColorAt(0.0, mix(ACCENT_HI, ACCENT, 0.45 - 0.45 * h))
            g.setColorAt(1.0, mix(ACCENT, ACCENT_LO, 0.55 - 0.3 * h))
            p.setPen(QPen(mix(ACCENT, ACCENT_HI, h), 1.0))
            p.setBrush(QBrush(g))
            txt = QColor(ACCENT_INK)
        else:
            quiet = self._kind == "quiet"
            fill = mix(INSET if quiet else CARD_HOVER, RAISED, h)
            p.setPen(QPen(mix(HAIR if quiet else HAIR_STRONG, ACCENT, h * 0.55), 1.0))
            p.setBrush(fill)
            txt = mix(TEXT_DIM, TEXT, 0.5 + 0.5 * h)
        p.drawPath(path)
        if self.hasFocus() and en:
            p.setPen(QPen(qc(ACCENT_HI, 200), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(panel_path(r.adjusted(-1.6, -1.6, 1.6, 1.6), CUT_S + 2.5))
        x = r.left()
        if self._icon:
            draw_icon(p, self._icon, QRectF(r.left() + 12, r.center().y() - 7.5, 15, 15), txt, 1.8)
            x += 20
        draw_text(p, QRectF(x, r.top(), r.right() - x, r.height()), self.text().upper(), self._font, txt, AL_C)


class Toggle(QAbstractButton):
    """Angular two-state switch. `.clicked(bool)` = user, `.setChecked` = silent
    from code. Any change plays a single glow pulse."""

    TW, TH = 48, 22

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._knob = Tween(self, 0.0, DUR_FAST)
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._pulse = Tween(self, 0.0, 520)
        self._font = theme.font("body", 13, theme.W_MED)
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked):
        if not self.isVisible():
            self._knob.jump(1.0 if checked else 0.0)
            return
        self._knob.to(1.0 if checked else 0.0)
        self._pulse.run_once(520)

    def sizeHint(self) -> QSize:
        w = self.TW + 12
        if self.text():
            w += 12 + QFontMetrics(self._font).horizontalAdvance(self.text())
        return QSize(w, 32)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def showEvent(self, e):
        super().showEvent(e)
        self._knob.jump(1.0 if self.isChecked() else 0.0)

    def enterEvent(self, e):
        self._hover.to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover.to(0.0)
        super().leaveEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k, h = self._knob.value, self._hover.value
        en = self.isEnabled()
        if not en:
            p.setOpacity(0.42)
        tr = QRectF(6, (self.height() - self.TH) / 2, self.TW, self.TH)
        pk = self._pulse.value
        if 0.0 < pk < 1.0:
            env = fx.pulse(pk)
            grow = 2 + 6 * pk
            p.setPen(QPen(qc(ACCENT_HI if self.isChecked() else TEXT_DIM, int(170 * env)), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(chamfer(tr.adjusted(-grow, -grow, grow, grow), tl=7 + grow, br=7 + grow))
        if k > 0.02:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(ACCENT, int(64 * k)))
            p.drawPath(chamfer(tr.adjusted(-3, -3, 3, 3), tl=9, br=9))
        g = QLinearGradient(0, tr.top(), 0, tr.bottom())
        g.setColorAt(0.0, mix(INSET, ACCENT_HI, k))
        g.setColorAt(1.0, mix(INSET, ACCENT_LO, k))
        p.setPen(QPen(mix(mix(HAIR_STRONG, TEXT_FAINT, h), ACCENT_HI, k), 1.0))
        p.setBrush(QBrush(g))
        p.drawPath(chamfer(tr, tl=7, br=7))
        kw, kh = 16.0, self.TH - 8
        kx = tr.left() + 4 + k * (self.TW - 8 - kw)
        knob = QRectF(kx, tr.center().y() - kh / 2, kw, kh)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc("#000000", 90))
        p.drawPath(chamfer(knob.translated(0, 1.2), tl=3.5, br=3.5))
        p.setBrush(mix(TEXT_DIM, "#ffffff", k))
        p.drawPath(chamfer(knob, tl=3.5, br=3.5))
        if self.hasFocus() and en:
            p.setPen(QPen(qc(ACCENT_HI, 200), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(chamfer(tr.adjusted(-4, -4, 4, 4), tl=11, br=11))
        if self.text():
            x = tr.right() + 12
            draw_text(p, QRectF(x, 0, self.width() - x, self.height()), self.text(), self._font,
                      TEXT if en else TEXT_DIM, AL_L)


# ═════════════════════════════ scrolling ═════════════════════════════


class _ScrollThumb(QWidget):
    W = 5

    def __init__(self, area: "ScrollArea"):
        super().__init__(area)
        self._area = area
        self._alpha = Tween(self, 0.0, DUR)
        self._hover = False
        self._grab = None
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.setInterval(900)
        self._hide.timeout.connect(self._fade_out)
        self.setFixedWidth(self.W + 6)
        self.setMouseTracking(True)
        self.hide()

    def _fade_out(self):
        if not self._hover and self._grab is None:
            self._alpha.to(0.0)

    def poke(self):
        self._alpha.to(1.0)
        self._hide.start()

    def _handle(self):
        sb = self._area.verticalScrollBar()
        rng = sb.maximum() - sb.minimum()
        if rng <= 0:
            return None
        page = sb.pageStep()
        hh = max(36.0, self.height() * page / (rng + page))
        y = (self.height() - hh) * (sb.value() - sb.minimum()) / rng
        return QRectF(3, y, self.W, hh)

    def paintEvent(self, event):
        h = self._handle()
        if h is None or self._alpha.value < 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        a = self._alpha.value
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(ACCENT_LO if (self._hover or self._grab is not None) else HAIR_STRONG, int(230 * a)))
        p.drawPath(chamfer(h, tl=2, br=2))

    def enterEvent(self, e):
        self._hover = True
        self._alpha.to(1.0)

    def leaveEvent(self, e):
        self._hover = False
        self._hide.start()

    def mousePressEvent(self, e):
        h = self._handle()
        if h is None:
            return
        y = e.position().y()
        if h.top() <= y <= h.bottom():
            self._grab = y - h.top()
        else:
            self._grab = h.height() / 2
            self._drag_to(y)
        self.update()

    def mouseMoveEvent(self, e):
        if self._grab is not None:
            self._drag_to(e.position().y())

    def mouseReleaseEvent(self, e):
        self._grab = None
        self._hide.start()
        self.update()

    def _drag_to(self, y):
        sb = self._area.verticalScrollBar()
        h = self._handle()
        if h is None:
            return
        span = max(1.0, self.height() - h.height())
        f = fx.clamp((y - self._grab) / span, 0.0, 1.0)
        sb.setValue(int(sb.minimum() + f * (sb.maximum() - sb.minimum())))


class ScrollArea(QScrollArea):
    """Scroll area with no native scrollbars: a slim painted thumb floats over
    the right edge, fades in on scroll/hover and is draggable."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self._thumb = _ScrollThumb(self)
        sb = self.verticalScrollBar()
        sb.valueChanged.connect(self._on_scroll)
        sb.rangeChanged.connect(lambda *_: self._layout_thumb())

    def setWidget(self, w):
        super().setWidget(w)
        w.setAutoFillBackground(False)

    def _on_scroll(self, *_):
        self._layout_thumb()
        self._thumb.poke()
        self._thumb.update()

    def _layout_thumb(self):
        sb = self.verticalScrollBar()
        has = sb.maximum() > sb.minimum()
        self._thumb.setVisible(has)
        self._thumb.setGeometry(self.width() - self._thumb.width() - 1, 4,
                                self._thumb.width(), max(0, self.height() - 8))
        if has:
            self._thumb.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_thumb()


# ═════════════════════════════ toasts ═════════════════════════════


def _wrap(fm: QFontMetrics, text: str, width: int, limit: int = 3) -> list:
    """Greedy word wrap to at most `limit` lines; whatever still overflows is elided."""
    words, out = text.split() or [""], []
    while words and len(out) < limit - 1:
        line = words.pop(0)
        while words and fm.horizontalAdvance(f"{line} {words[0]}") <= width:
            line = f"{line} {words.pop(0)}"
        out.append(line)
    if words:
        out.append(" ".join(words))
    return [fm.elidedText(s, Qt.TextElideMode.ElideRight, width) for s in out]


class ToastHost(QWidget):
    """Stacked toasts, bottom-right of its page. Painted in one pass; the
    16 ms timer only runs while a toast is on screen."""

    IN, OUT = 0.18, 0.45

    def __init__(self, page: QWidget):
        super().__init__(page)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._items = []
        self._font = theme.font("body", 12.5, theme.W_SEMI)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def reposition(self):
        par = self.parentWidget()
        if par is not None:
            self.setGeometry(par.rect())
            self.raise_()

    def show_message(self, text: str, kind: str = "info", ms: int = 3200):
        if len(text) > 160:
            text = text[:157] + "…"
        self._items.append({"text": text, "kind": kind, "t0": time.monotonic(), "ttl": ms / 1000.0})
        self._items = self._items[-3:]
        self.reposition()
        self.show()
        self.raise_()
        if not self._timer.isActive():
            self._timer.start()

    def _tick(self):
        now = time.monotonic()
        self._items = [i for i in self._items if now - i["t0"] < i["ttl"] + self.OUT]
        if not self._items:
            self._timer.stop()
            self.hide()
        self.update()

    def paintEvent(self, event):
        if not self._items:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fm = QFontMetrics(self._font)
        now = time.monotonic()
        y = self.height() - 22
        for it in reversed(self._items):
            age = now - it["t0"]
            a_in = fx.out_cubic(age / self.IN)
            a_out = 1.0 - fx.clamp((age - it["ttl"]) / self.OUT, 0.0, 1.0)
            lines = _wrap(fm, it["text"], max(120, min(520, self.width() - 84)))
            w = max(fm.horizontalAdvance(s) for s in lines) + 42
            h = 34 + 17 * (len(lines) - 1)
            x = self.width() - w - 28
            yy = y - h + (1 - a_in) * 10
            r = QRectF(x, yy, w, h)
            kind = it["kind"]
            col = QColor(theme.state_color("neutral" if kind == "info" else kind))
            p.setOpacity(a_in * a_out)
            p.setPen(QPen(qc(col, 140) if kind in ("ok", "bad", "warn") else QColor(HAIR_STRONG), 1.0))
            p.setBrush(QColor(RAISED))
            p.drawPath(panel_path(r, CUT_S + 2))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col if kind != "info" else QColor(HAIR_STRONG))
            p.drawRect(QRectF(r.left() + 9, r.top() + 9, 2.5, h - 18))
            for n, line in enumerate(lines):
                draw_text(p, QRectF(r.left() + 22, r.top() + 8 + 17 * n, w - 28, 18), line, self._font, TEXT, AL_L)
            y -= h + 8


# ═════════════════════════════ key / value rows ═════════════════════════════


class KeyValues(QWidget):
    """Painted two-column readout. rows: [(key, value, kind)], kind picks the
    value colour (ok | warn | bad | neutral | dim | accent)."""

    ROW = 26

    def __init__(self, rows=(), parent=None):
        super().__init__(parent)
        self._rows = []
        self._kf = theme.font("body", 12, theme.W_REG)
        self._vf = theme.font("mono", 11.5, theme.W_MED)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.set_rows(rows)

    def set_rows(self, rows):
        self._rows = [list(r) + ["neutral"] * (3 - len(r)) for r in rows]
        self.setFixedHeight(max(1, len(self._rows) * self.ROW))
        self.update()

    def set_value(self, key: str, value: str, kind: str = None):
        for r in self._rows:
            if r[0] == key:
                if r[1] != value or (kind is not None and r[2] != kind):
                    r[1] = value
                    if kind is not None:
                        r[2] = kind
                    self.update()
                return
        self._rows.append([key, value, kind or "neutral"])
        self.setFixedHeight(len(self._rows) * self.ROW)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(260, len(self._rows) * self.ROW)

    def paintEvent(self, event):
        p = QPainter(self)
        fm = QFontMetrics(self._vf)
        for i, (k, v, kind) in enumerate(self._rows):
            y = i * self.ROW
            if i:
                p.setPen(QPen(QColor(HAIR), 1.0))
                p.drawLine(0, y, self.width(), y)
            kw = QFontMetrics(self._kf).horizontalAdvance(k) + 18
            draw_text(p, QRectF(0, y, kw, self.ROW), k, self._kf, TEXT_DIM, AL_L)
            col = {"ok": ACCENT, "warn": theme.AMBER, "bad": theme.RED, "dim": TEXT_FAINT,
                   "accent": ACCENT_HI, "info": theme.BLUE}.get(kind, TEXT)
            room = max(20, self.width() - kw)
            draw_text(p, QRectF(kw, y, room, self.ROW), fm.elidedText(str(v), Qt.TextElideMode.ElideMiddle, int(room)),
                      self._vf, col, AL_R)


# ═════════════════════════════ small layout helpers ═════════════════════════════


def hrow(*widgets, spacing=12) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(spacing)
    for w in widgets:
        row.addWidget(w)
    return row


# ═════════════════════════════ page base ═════════════════════════════


class Page(QWidget):
    """Base page. The window paints the backdrop, so a page is transparent;
    it owns a toast host and an optional scrolling body."""

    key = ""
    title = ""
    subtitle = ""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.toast = ToastHost(self)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.toast.reposition()

    def notify(self, text: str, kind: str = "info"):
        self.toast.show_message(text, kind)

    def scrolled_root(self, mx: int = 4, my: int = 4, spacing: int = 12) -> QVBoxLayout:
        """Body inside the painted-thumb ScrollArea: pages lay out to their
        size hints and scroll rather than clip when the window is short."""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = ScrollArea(self)
        outer.addWidget(self.scroll)
        inner = QWidget()
        self.scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(mx, my, mx, my)
        lay.setSpacing(spacing)
        self.toast.raise_()
        return lay

    def on_show(self):
        """Called when the page becomes current (restart bounded animations)."""

    def set_connected(self, ok):
        """The headset started / stopped answering: enable or disable the controls."""

    def shutdown(self):
        """Release timers / frame-clock subscriptions before the window dies."""
