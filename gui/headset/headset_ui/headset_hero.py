"""The hero: the headset painted in code, wearing the user's Chroma colour.

The art itself lives in art.py. This widget owns the card chrome, the placement,
the slow Chroma breathing, hit-testing (earcups -> Chroma, microphone -> Audio,
band and status LED -> Device) and the readout row underneath.

The breathing glow is interface atmosphere only: the headset's own lighting is a
static colour. It runs only while the lights are on, the headset answers and the
window is visible; the FrameClock is released otherwise.
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import fx, theme
from .art import BOUNDS, HeadsetArt
from .icons import draw_icon
from .instruments import ChromaState, Readout, Swatches
from .kit import AL_C, AL_L, AL_R, Card, FrameClock, Tween, chamfer, draw_text, panel_path
from .theme import ACCENT, BG, BLUE, DUR, DUR_FAST, DUR_SLOW, HAIR_STRONG, INSET, RAISED, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc

ZONE_ORDER = ("led", "mic", "cup_l", "cup_r", "band")      # hit-test priority
ZONE_TAG = {
    "cup_l": ("Earcup lighting", "Chroma"),
    "cup_r": ("Earcup lighting", "Chroma"),
    "mic": ("Microphone", "Sidetone"),
    "band": ("Headband", "Device"),
    "led": ("Status LED", "Device"),
}
BREATH_PERIOD_S = 6.0
BREATH_FRAME_MS = 66          # ~15 fps: the swing is slow, more frames would only cost CPU
FROZEN_BREATH = 0.62          # screenshots: a fixed, pleasant phase


class HeadsetHero(Card):
    zone_clicked = pyqtSignal(str)        # cup_l | cup_r | mic | band | led
    readout_clicked = pyqtSignal(str)     # lights | eq | sidetone
    color_chosen = pyqtSignal(str)        # a quick chip

    def __init__(self, state: ChromaState, frozen: bool = False, parent=None):
        super().__init__("", "", parent, hero=True, pad=(16, 14, 16, 16))
        self.state = state
        self._frozen = frozen
        self.art = HeadsetArt()
        self._baked_ppm = 0.0
        self._want_ppm = 0.0
        self._zones = None
        self._lights = True
        self._online = None               # None = still connecting
        self._link = None
        self._hover = ""
        self._tag_text = None
        self._t = 0.0
        self._breath = FROZEN_BREATH
        self._bake_id = 0
        self._frames = None               # (key, dim frame, bright frame): the idle breathing cache
        self._seen = None                 # key of the previous paint
        self._k = Tween(self, 1.0, DUR_SLOW)
        self._tag = Tween(self, 0.0, DUR_FAST)
        self._chips = Tween(self, 1.0, DUR, on_change=self._chips_changed)
        self._rebake = QTimer(self)
        self._rebake.setSingleShot(True)
        self._rebake.setInterval(140)
        self._rebake.timeout.connect(self._do_rebake)
        self._cap_font = theme.font("mono", 9.5, theme.W_MED, 1.2)
        self._hex_font = theme.font("mono", 11, theme.W_SEMI, 0.8)
        self._tag_font = theme.font("body", 12, theme.W_SEMI, 0.2)
        self.setMouseTracking(True)

        lay = self.body()
        lay.setSpacing(0)
        lay.addStretch(1)
        self._bottom = QWidget()
        bl = QVBoxLayout(self._bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.r_lights = Readout("Lights", "—")
        self.r_eq = Readout("Profile", "—")
        self.r_side = Readout("Sidetone", "—")
        for key, w in (("lights", self.r_lights), ("eq", self.r_eq), ("sidetone", self.r_side)):
            row.addWidget(w)
            w.clicked.connect(lambda k=key: self.readout_clicked.emit(k))
        bl.addLayout(row)
        chips = QHBoxLayout()
        chips.addStretch(1)
        self.swatches = Swatches(24, 7)
        self.swatches.chosen.connect(self.color_chosen)
        chips.addWidget(self.swatches)
        chips.addStretch(1)
        bl.addLayout(chips)
        lay.addWidget(self._bottom)

        state.changed.connect(self._on_chroma)
        self._on_chroma()

    # ── state in ──
    def set_online(self, ok):
        self._online = ok
        self._retarget()
        self.update()

    def set_lights(self, on: bool):
        self._lights = bool(on)
        self.r_lights.set_value("On" if on else "Off", "ok" if on else "dim")
        self._retarget()

    def set_link(self, kind):
        self._link = kind
        self.update(self._art_rect().toAlignedRect())

    def set_eq(self, mode):
        self.r_eq.set_value(fx.EQ_LABELS.get(mode, "—"), "neutral" if mode else "dim")

    def set_chips(self, on: bool, animate: bool = True):
        """The Chroma page carries its own colour row, so these quick chips step
        aside there (they keep their space: the art never rescales)."""
        if animate:
            self._chips.to(1.0 if on else 0.0)
        else:
            self._chips.jump(1.0 if on else 0.0)

    def _chips_changed(self):
        self.swatches.set_fade(self._chips.value)

    def set_sidetone(self, on: bool, level: int):
        self.r_side.set_value(f"On · {level}" if on else "Off", "ok" if on else "dim")

    def _on_chroma(self):
        lit = self._lights and self._online
        self.set_edge(self.state.ui(), 1.0 if lit else 0.35)
        self.swatches.set_current(self.state.target())
        self.update()

    def _retarget(self):
        lit = bool(self._lights and self._online)
        self._k.to(1.0 if lit else 0.0)
        self._on_chroma()
        self._sync_clock()

    # ── breathing ──
    def _sync_clock(self):
        clock = FrameClock.instance()
        if self._k.target > 0.5 and self.isVisible() and not self._frozen:
            clock.subscribe(self._tick, BREATH_FRAME_MS)
        else:
            clock.unsubscribe(self._tick)

    def _tick(self, dt):
        self._t += dt
        self._breath = fx.breath(self._t, BREATH_PERIOD_S)
        self.update(self._art_rect().toAlignedRect())

    def showEvent(self, e):
        super().showEvent(e)
        self._sync_clock()

    def hideEvent(self, e):
        super().hideEvent(e)
        FrameClock.instance().unsubscribe(self._tick)
        self._drop_cache()

    def shutdown(self):
        FrameClock.instance().unsubscribe(self._tick)
        self._rebake.stop()
        self._drop_cache()

    def _drop_cache(self):
        self._frames = None
        self._seen = None

    # ── placement ──
    def _art_rect(self) -> QRectF:
        top = 40.0
        bottom = float(self._bottom.geometry().top()) - 8.0
        return QRectF(14.0, top, max(40.0, self.width() - 28.0), max(40.0, bottom - top))

    def _place(self):
        ar = self._art_rect()
        s = min(ar.width() / BOUNDS.width(), ar.height() / BOUNDS.height())
        cx = ar.center().x() - s * BOUNDS.center().x()
        cy = ar.center().y() - s * BOUNDS.center().y()
        return s, cx, cy

    def _bake(self, ppm: float):
        self.art.bake(ppm)
        self._baked_ppm = ppm
        self._bake_id += 1
        self._zones = self.art.zones()

    def _do_rebake(self):
        if self._want_ppm > 0:
            self._bake(self._want_ppm)
            self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._baked_ppm > 0:
            s, _cx, _cy = self._place()
            ppm = fx.clamp(s * self.devicePixelRatioF() * 1.25, 2.0, 5.0)
            if abs(ppm / self._baked_ppm - 1.0) > 0.18:
                self._want_ppm = ppm
                self._rebake.start()

    # ── hit testing ──
    def _zone_at(self, pos: QPointF) -> str:
        if self._zones is None or not self._art_rect().contains(pos):
            return ""
        s, cx, cy = self._place()
        pt = QPointF((pos.x() - cx) / s, (pos.y() - cy) / s)
        for name in ZONE_ORDER:
            if self._zones[name].contains(pt):
                return name
        return ""

    def mouseMoveEvent(self, e):
        z = self._zone_at(e.position())
        if z != self._hover:
            if z:
                self._tag_text = ZONE_TAG[z]
            self._hover = z
            self._tag.to(1.0 if z else 0.0)
            self.setCursor(Qt.CursorShape.PointingHandCursor if z else Qt.CursorShape.ArrowCursor)
            self.update(self._art_rect().toAlignedRect())
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        if self._hover:
            self._hover = ""
            self._tag.to(0.0)
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update(self._art_rect().toAlignedRect())
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            z = self._zone_at(e.position())
            if z:
                self.zone_clicked.emit(z)
                return
        super().mousePressEvent(e)

    # ── paint ──
    def _led_color(self):
        if not self._online:
            return None
        return QColor(ACCENT) if self._link == "wireless" else QColor(BLUE) if self._link == "bluetooth" else None

    def _paint_scene(self, p: QPainter, breath: float):
        """Card chrome plus the headset, both inside the card's cut corners."""
        self.paint_chrome(p)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipPath(panel_path(QRectF(self.rect()).adjusted(1, 1, -1, -1), theme.CUT_M))
        s, cx, cy = self._place()
        p.save()
        p.translate(cx, cy)
        p.scale(s, s)
        self.art.paint(p, self.state.qcolor(), self._k.value, breath, self._hover, self._led_color())
        p.restore()
        p.setClipping(False)

    def _scene_key(self):
        return (self.state.qcolor().rgb(), self._hover, self._online, self._link, self.width(), self.height(),
                self._bake_id, self.devicePixelRatioF(), self._edge_color.rgb(), round(self._edge_k, 3))

    def _render_frame(self, breath: float) -> QPixmap:
        dpr = self.devicePixelRatioF()
        pm = QPixmap(max(1, int(self.width() * dpr + 0.5)), max(1, int(self.height() * dpr + 0.5)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QColor(BG))                 # opaque, on the flat backdrop the card sits on
        q = QPainter(pm)
        self._paint_scene(q, breath)
        q.end()
        return pm

    def _steady_frames(self):
        """While the picture only breathes, painting it live costs ~14 ms a frame.
        Instead the dim and the bright extremes are rendered once and cross-faded.
        A frame is only cached once the same picture was asked for twice in a row,
        so a colour drag (a new picture every frame) always paints live."""
        key = self._scene_key()
        if self._frames is not None and self._frames[0] == key:
            return self._frames[1], self._frames[2]
        if self._seen == key:
            self._frames = (key, self._render_frame(0.0), self._render_frame(1.0))
            return self._frames[1], self._frames[2]
        self._seen = key
        return None

    def paintEvent(self, event):
        s, cx, cy = self._place()
        if self._baked_ppm == 0.0:
            self._bake(fx.clamp(s * self.devicePixelRatioF() * 1.25, 2.0, 5.0))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        steady = self._k.value >= 0.999 and self._online is True and not self._frozen and self._t > 0.0
        frames = self._steady_frames() if steady else None
        if frames is not None:
            p.drawPixmap(0, 0, frames[0])
            p.setOpacity(fx.clamp(self._breath, 0.0, 1.0))
            p.drawPixmap(0, 0, frames[1])
            p.setOpacity(1.0)
        else:
            self._paint_scene(p, self._breath)
        p.setClipPath(panel_path(QRectF(self.rect()).adjusted(1, 1, -1, -1), theme.CUT_M))
        col = self.state.qcolor()

        # engraved labels: what this picture is, and the colour it is showing
        r = QRectF(self.rect())
        draw_text(p, QRectF(r.left() + 20, r.top() + 15, 160, 14), "CHROMA PREVIEW", self._cap_font, TEXT_FAINT, AL_L)
        hx = self.state.hex().upper()
        draw_text(p, QRectF(r.right() - 150, r.top() + 14, 126, 16), hx, self._hex_font,
                  mix(TEXT_DIM, TEXT, 0.4), AL_R)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawPath(chamfer(QRectF(r.right() - 20, r.top() + 15, 9, 9), tl=2.5, br=2.5))

        # hover tag
        tk = self._tag.value
        if tk > 0.02 and self._tag_text:
            name, page = self._tag_text
            fm = QFontMetrics(self._tag_font)
            label = f"{name}   ›   {page}"
            w = fm.horizontalAdvance(label) + 28
            tag = QRectF(r.center().x() - w / 2, r.top() + 36 - 6 * (1 - tk), w, 26)
            p.setOpacity(tk)
            p.setPen(QPen(qc(ACCENT, 120), 1.0))
            p.setBrush(QColor(RAISED))
            p.drawPath(panel_path(tag, 7))
            draw_text(p, tag, label, self._tag_font, TEXT, AL_C)
            p.setOpacity(1.0)

        # connection overlay
        if self._online is not True:
            ar = self._art_rect()
            msg = "CONNECTING" if self._online is None else "NO HEADSET RESPONDING"
            fm = QFontMetrics(self._cap_font)
            w = fm.horizontalAdvance(msg) + 56
            pill = QRectF(ar.center().x() - w / 2, ar.bottom() - 40, w, 30)
            p.setPen(QPen(qc(HAIR_STRONG, 255), 1.0))
            p.setBrush(qc(INSET, 235))
            p.drawPath(panel_path(pill, 8))
            draw_icon(p, "plug", QRectF(pill.left() + 12, pill.center().y() - 8, 16, 16), TEXT_DIM, 1.6)
            draw_text(p, QRectF(pill.left() + 34, pill.top(), pill.width() - 40, pill.height()), msg,
                      self._cap_font, TEXT_DIM if self._online is None else mix(TEXT_DIM, TEXT, 0.4), AL_L)

