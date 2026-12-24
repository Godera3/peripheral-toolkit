"""Window shell: sidebar, telemetry rail, hero, page host, status strip, and the
command line (`--demo`, `--screenshot`, ...)."""

from __future__ import annotations

import argparse
import os
import sys
import time

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QIcon, QKeySequence, QLinearGradient, QPainter, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QSizePolicy, QVBoxLayout, QWidget

from . import fx, theme
from .backend import DemoCore, HeadsetBackend
from .headset_hero import HeadsetHero
from .icons import draw_icon
from .instruments import BatteryRing, ChromaState, LinkBadge, SidetoneReadout
from .kit import AL_L, Chip, Label, StatusLight, Tween, chamfer, draw_text, panel_path
from .pages import AudioPage, ChromaPage, DevicePage
from .theme import (
    ACCENT, ACCENT_HI, ACCENT_INK, ACCENT_LO, BG, HAIR, RED, SURFACE, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc,
)

PAGES = (("Audio", "audio", "audio"), ("Chroma", "chroma", "chroma"), ("Device", "device", "device"))
PAGE_KEYS = [k for _n, _i, k in PAGES]

PANEL_W = 436
RAIL_H = 84

_FAIL_TEXT = {"backend": "Backend not loaded", "settings": "Could not save settings",
              "eq": "Sound profile failed", "lights": "Lighting failed", "color": "Colour failed",
              "sidetone": "Sidetone failed"}


# ═════════════════════════════ sidebar ═════════════════════════════


class Sidebar(QWidget):
    selected = pyqtSignal(int)

    ITEM_H, GAP, TOP = 44, 4, 100

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(theme.SIDEBAR_W)
        self._index = 0
        self._hover = -1
        self._pos = Tween(self, 0.0, 220)
        self._hov = [Tween(self, 0.0, 150) for _ in PAGES]
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _rect(self, i, frac=None):
        y = self.TOP + (i if frac is None else frac) * (self.ITEM_H + self.GAP)
        return QRectF(10, y, self.width() - 20, self.ITEM_H)

    def set_index(self, i: int, animate: bool = True):
        self._index = i
        if animate and self.isVisible():
            self._pos.to(float(i))
        else:
            self._pos.jump(float(i))
        self.update()

    def _hit(self, pos):
        return next((i for i in range(len(PAGES)) if self._rect(i).contains(pos)), -1)

    def mouseMoveEvent(self, e):
        i = self._hit(e.position())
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
        i = self._hit(e.position())
        if e.button() == Qt.MouseButton.LeftButton and i >= 0:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.selected.emit(i)

    def keyPressEvent(self, e):
        d = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(e.key())
        if d:
            self.selected.emit(max(0, min(len(PAGES) - 1, self._index + d)))
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(SURFACE))
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(w - 1, 0, w - 1, h)

        # brand: our own glyph (audio bars), no vendor artwork
        badge = QRectF(18, 20, 34, 34)
        g = QLinearGradient(0, badge.top(), 0, badge.bottom())
        g.setColorAt(0.0, QColor(ACCENT_HI))
        g.setColorAt(1.0, QColor(ACCENT_LO))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(ACCENT, 48))
        p.drawPath(chamfer(badge.adjusted(-3, -3, 3, 3), tl=11, br=11))
        p.setBrush(g)
        p.drawPath(chamfer(badge, tl=8, br=8))
        draw_icon(p, "audio", badge.adjusted(6, 6, -6, -6), ACCENT_INK, 2.0)
        draw_text(p, QRectF(62, 18, w - 66, 20), "AUDIO", theme.font("display", 18, theme.W_BOLD, 1.4), TEXT, AL_L)
        draw_text(p, QRectF(62, 37, w - 66, 16), "CONSOLE", theme.font("body", 9.5, theme.W_BOLD, 2.6), TEXT_DIM, AL_L)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(18, 76, w - 18, 76)

        # selection: a chamfered frame that slides between items
        fr = self._rect(0, self._pos.value)
        path = panel_path(fr, 9)
        wash = QLinearGradient(fr.left(), 0, fr.right(), 0)
        wash.setColorAt(0.0, qc(ACCENT, 44))
        wash.setColorAt(1.0, qc(ACCENT, 5))
        p.setPen(Qt.PenStyle.NoPen)
        p.fillPath(path, wash)
        p.setPen(QPen(qc(ACCENT, 90), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(ACCENT_HI, 60))
        p.drawRect(QRectF(fr.left() - 4, fr.top() + 10, 8, fr.height() - 20))
        p.setBrush(QColor(ACCENT_HI))
        p.drawRect(QRectF(fr.left() - 1, fr.top() + 11, 3, fr.height() - 22))

        nf = theme.font("display", 17, theme.W_SEMI, 1.0)
        kf = theme.font("mono", 9.5, theme.W_REG)
        for i, (name, icon, _k) in enumerate(PAGES):
            r = self._rect(i)
            near = max(0.0, 1.0 - abs(self._pos.value - i))
            hov = self._hov[i].value
            if hov > 0.01 and near < 0.99:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc("#ffffff", int(9 * hov)))
                p.drawPath(panel_path(r, 9))
            col = mix(mix(TEXT_DIM, TEXT, hov), TEXT, near)
            icol = mix(mix(TEXT_DIM, TEXT, hov), ACCENT_HI, near)
            draw_icon(p, icon, QRectF(r.left() + 14, r.center().y() - 9, 18, 18), icol, 1.7)
            draw_text(p, QRectF(r.left() + 44, r.top(), r.width() - 70, r.height()), name.upper(), nf, col, AL_L)
            draw_text(p, QRectF(r.right() - 34, r.top(), 26, r.height()), f"^{i + 1}", kf, TEXT_FAINT,
                      Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        if self.hasFocus():
            p.setPen(QPen(qc(ACCENT_HI, 130), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(panel_path(self._rect(self._index).adjusted(-1, -1, 1, 1), 9))

        f = theme.font("mono", 9.5, theme.W_REG)
        draw_text(p, QRectF(20, h - 44, w - 30, 14), "hidraw I/O", f, TEXT_FAINT, AL_L)
        draw_text(p, QRectF(20, h - 29, w - 30, 14), "runs locally", f, TEXT_FAINT, AL_L)


# ═════════════════════════════ telemetry rail ═════════════════════════════


class _DeviceName(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._sub = "connecting"
        self._state = "idle"               # idle | on | off
        self.setMinimumWidth(170)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_sub(self, text: str, state: str):
        self._sub, self._state = text, state
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(250, 56)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, mid = self.width(), self.height() / 2
        draw_text(p, QRectF(0, mid - 33, w, 14), "DEVICE", theme.font("body", 9.5, theme.W_BOLD, 1.8),
                  TEXT_FAINT, AL_L)
        nf = theme.font("display", 20, theme.W_BOLD, 0.8)
        name = "BARRACUDA X CHROMA"
        draw_text(p, QRectF(0, mid - 19, w, 24), QFontMetrics(nf).elidedText(name, Qt.TextElideMode.ElideRight, w),
                  nf, TEXT if self._state == "on" else TEXT_DIM, AL_L)
        mf = theme.font("mono", 10, theme.W_REG)
        dot = {"on": ACCENT, "off": RED}.get(self._state, TEXT_FAINT)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(dot))
        p.drawEllipse(QRectF(3.5, mid + 10.5, 6.4, 6.4))
        draw_text(p, QRectF(15, mid + 6, w - 15, 16),
                  QFontMetrics(mf).elidedText(self._sub, Qt.TextElideMode.ElideRight, w - 15), mf, TEXT_DIM, AL_L)


class Rail(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(RAIL_H)
        self._cuts = []
        self._chroma = QColor(ACCENT)
        self._fw = None
        self._online = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 8, 16, 8)
        lay.setSpacing(0)
        self.device = _DeviceName()
        lay.addWidget(self.device, 1)

        def cell():
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(14, 0, 8, 0)
            row.setSpacing(10)
            lay.addWidget(box)
            self._cuts.append(box)
            return row

        def column(row, title, widget):
            col = QVBoxLayout()
            col.setSpacing(5)
            col.addStretch(1)
            col.addWidget(Label(title, "caption"))
            col.addWidget(widget)
            col.addStretch(1)
            row.addLayout(col)

        batt = cell()
        self.ring = BatteryRing(54)
        batt.addWidget(self.ring)
        self.batt_text = Label("—", "mono")
        self.batt_text.setFixedWidth(88)
        self.batt_col = QWidget()
        bl = QVBoxLayout(self.batt_col)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(5)
        bl.addStretch(1)
        bl.addWidget(Label("Battery", "caption"))
        bl.addWidget(self.batt_text)
        bl.addStretch(1)
        batt.addWidget(self.batt_col)

        link = cell()
        self.badge = LinkBadge()
        column(link, "Link", self.badge)

        side = cell()
        self.sidetone = SidetoneReadout()
        column(side, "Sidetone", self.sidetone)

    def set_battery(self, pct, charging):
        self.ring.set_battery(pct, charging)
        st = self.ring.state()
        self.batt_text.setText({"charging": "charging", "low": "low", "warn": "getting low",
                                "ok": "on battery", "unknown": "—"}[st])

    def set_link(self, kind):
        self.badge.set_link(kind)

    def set_sidetone(self, on, level):
        self.sidetone.set_state(on, level)

    def set_firmware(self, fw):
        self._fw = fw
        self._refresh_sub()

    def set_connected(self, ok):
        self._online = ok
        self._refresh_sub()
        if not ok:
            self.ring.set_unknown()
            self.badge.set_link(None)
            self.batt_text.setText("—")

    def _refresh_sub(self):
        if self._online is True:
            self.device.set_sub(f"FW {self._fw} · online" if self._fw else "online", "on")
        elif self._online is False:
            self.device.set_sub("no response", "off")
        else:
            self.device.set_sub("connecting", "idle")

    def set_chroma(self, color):
        self._chroma = QColor(color)
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.batt_col.setVisible(self.width() >= 800)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(SURFACE))
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        # the rail's accent edge wears the headset colour
        g = QLinearGradient(0, 0, 300, 0)
        g.setColorAt(0.0, qc(self._chroma, 230))
        g.setColorAt(1.0, qc(self._chroma, 0))
        p.setPen(QPen(g, 2.0))
        p.drawLine(0, self.height() - 1, 300, self.height() - 1)
        p.setPen(QPen(QColor(HAIR), 1.0))
        for box in self._cuts:
            x = box.x()
            p.drawLine(x, 20, x, self.height() - 20)


# ═════════════════════════════ status strip ═════════════════════════════


class StatusStrip(QWidget):
    def __init__(self, demo_mode: bool, parent=None):
        super().__init__(parent)
        self.setFixedHeight(theme.STATUS_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 8, 0)
        lay.setSpacing(8)
        self.light = StatusLight(TEXT_FAINT)
        self.text = Label("connecting…", "mono")
        self.msg = Label("", "mono")
        lay.addWidget(self.light)
        lay.addWidget(self.text)
        lay.addStretch(1)
        lay.addWidget(self.msg)
        if demo_mode:
            lay.addWidget(Chip("DEMO DATA", "accent"))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._clear)

    def _clear(self):
        self.msg.setText("")

    def set_link(self, ok: bool, detail: str):
        self.light.set_state(ACCENT if ok else RED)
        self.text.setText(detail)

    def flash(self, text: str, ms: int = 4000):
        self.msg.setText(text if len(text) <= 80 else text[:77] + "…")
        self._timer.start(ms)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(SURFACE))
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(0, 0, self.width(), 0)


# ═════════════════════════════ page host with crossfade ═════════════════════════════


class _Ghost(QWidget):
    """Snapshot of the outgoing page, fading away on top of the new one."""

    def __init__(self, host: QWidget, pm: QPixmap):
        super().__init__(host)
        self._pm = pm
        self._t = Tween(self, 1.0, 200, on_change=self.update)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(host.rect())
        self.raise_()
        self.show()
        self._t.to(0.0)
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._done)
        timer.start(230)

    def _done(self):
        self.hide()
        self.deleteLater()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setOpacity(max(0.0, self._t.value))
        p.drawPixmap(0, 0, self._pm)


class PageHost(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pages = []
        self.index = -1

    def add(self, page: QWidget):
        page.setParent(self)
        page.hide()
        self.pages.append(page)

    def current(self):
        return self.pages[self.index] if 0 <= self.index < len(self.pages) else None

    def _place(self, page):
        page.setGeometry(self.rect().adjusted(10, 12, -12, -10))

    def set_index(self, i: int, animate: bool = True):
        if i == self.index:
            return
        old = self.current()
        pm = self.grab() if (old is not None and animate and self.isVisible()) else None
        if old is not None:
            old.hide()
        self.index = i
        new = self.pages[i]
        self._place(new)
        new.show()
        new.on_show()
        if pm is not None:
            _Ghost(self, pm)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for pg in self.pages:
            self._place(pg)

    def paintEvent(self, event):
        QPainter(self).fillRect(self.rect(), QColor(BG))


# ═════════════════════════════ main window ═════════════════════════════


class _Backdrop(QWidget):
    def paintEvent(self, event):
        QPainter(self).fillRect(self.rect(), QColor(BG))


class MainWindow(QMainWindow):
    def __init__(self, backend: HeadsetBackend, frozen: bool = False):
        super().__init__()
        self.backend = backend
        backend.setParent(self)
        self.setWindowTitle("Barracuda X Chroma · Audio Console")
        self.setMinimumSize(980, 640)
        self.resize(1080, 720)
        self._first_color = True

        self.state = ChromaState(self, backend.snap["color"])

        central = _Backdrop()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(0)
        outer.addLayout(top, 1)
        self.sidebar = Sidebar()
        top.addWidget(self.sidebar)
        right = QVBoxLayout()
        right.setSpacing(0)
        top.addLayout(right, 1)
        self.rail = Rail()
        right.addWidget(self.rail)
        body = QHBoxLayout()
        body.setSpacing(0)
        right.addLayout(body, 1)
        hero_box = QWidget()
        hl = QVBoxLayout(hero_box)
        hl.setContentsMargins(12, 12, 2, 10)
        self.hero = HeadsetHero(self.state, frozen)
        hl.addWidget(self.hero)
        body.addWidget(hero_box, 1)
        self.host = PageHost()
        self.host.setFixedWidth(PANEL_W)
        body.addWidget(self.host)
        self.strip = StatusStrip(backend.is_demo)
        outer.addWidget(self.strip)

        self.audio_page = AudioPage(backend)
        self.chroma_page = ChromaPage(backend, self.state, self.apply_color)
        self.device_page = DevicePage(backend, self.state)
        self.pages = (self.audio_page, self.chroma_page, self.device_page)
        for page in self.pages:
            self.host.add(page)
        for page in self.pages:
            page.set_connected(False)           # until the first successful read

        self._wire()
        self.switch_to(0, animate=False)

    # ── wiring ──
    def _wire(self):
        b = self.backend
        self.sidebar.selected.connect(self.switch_to)
        for i in range(len(PAGES)):
            sc = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(lambda i=i: self.switch_to(i))

        b.connection.connect(self._on_connection)
        b.battery.connect(self.rail.set_battery)
        b.link.connect(self.rail.set_link)
        b.link.connect(self.hero.set_link)
        b.eq_mode.connect(self.hero.set_eq)
        b.lights.connect(self.hero.set_lights)
        b.sidetone.connect(self.hero.set_sidetone)
        b.sidetone.connect(self.rail.set_sidetone)
        b.firmware.connect(self.rail.set_firmware)
        b.color.connect(self._on_stored_color)
        b.result.connect(self._on_result)

        self.rail.sidetone.clicked.connect(lambda: self.switch_to(PAGE_KEYS.index("audio")))
        self.hero.zone_clicked.connect(self._on_zone)
        self.hero.readout_clicked.connect(self._on_readout)
        self.hero.color_chosen.connect(self.apply_color)
        self.state.changed.connect(self._on_chroma)
        self._on_chroma()

    # ── colour: one place, so every surface agrees ──
    def apply_color(self, hex_color: str):
        h = fx.normalize_hex(hex_color)
        if h:
            self.state.to(h)
            self.backend.set_color(h, True)

    def _on_stored_color(self, hex_color: str):
        if self._first_color:
            self._first_color = False
            self.state.jump(hex_color)
        else:
            self.state.to(hex_color)

    def _on_chroma(self):
        self.rail.set_chroma(self.state.ui())

    # ── navigation ──
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.host.setFixedWidth(PANEL_W if event.size().width() >= 1040 else PANEL_W - 28)

    def switch_to(self, index: int, animate: bool = True):
        if index == self.host.index:
            return
        self.sidebar.set_index(index, animate)
        self.host.set_index(index, animate)
        self.hero.set_chips(PAGE_KEYS[index] != "chroma", animate)

    def _on_zone(self, zone: str):
        key = {"cup_l": "chroma", "cup_r": "chroma", "mic": "audio", "band": "device", "led": "device"}[zone]
        self.switch_to(PAGE_KEYS.index(key))

    def _on_readout(self, key: str):
        self.switch_to(PAGE_KEYS.index("chroma" if key == "lights" else "audio"))

    # ── backend events ──
    def _on_connection(self, ok: bool, detail: str):
        self.strip.set_link(ok, detail)
        self.hero.set_online(ok)
        self.rail.set_connected(ok)
        for page in self.pages:
            page.set_connected(ok)

    def _on_result(self, op: str, ok: bool, message: str):
        self.strip.flash(message if ok else _FAIL_TEXT.get(op, f"{op} failed"))
        if not ok:
            cur = self.host.current()
            if cur is not None:
                cur.notify(message, "bad")

    def closeEvent(self, event):
        self.backend.shutdown()
        self.hero.shutdown()
        for page in self.host.pages:
            page.shutdown()
        super().closeEvent(event)


# ═════════════════════════════ entry point ═════════════════════════════


def app_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    g = QLinearGradient(0, 0, 0, 64)
    g.setColorAt(0.0, QColor(ACCENT_HI))
    g.setColorAt(1.0, QColor(ACCENT_LO))
    p.setBrush(g)
    p.drawPath(chamfer(QRectF(3, 3, 58, 58), tl=16, br=16))
    draw_icon(p, "audio", QRectF(14, 14, 36, 36), ACCENT_INK, 2.4)
    p.end()
    return QIcon(pm)


def _pump(app: QApplication, ms: int):
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.008)


def _shoot(app, win: MainWindow, index: int, path: str, settle_ms: int):
    win.switch_to(index, animate=False)
    _pump(app, settle_ms)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    pm = win.grab()
    if not pm.save(path):
        raise SystemExit(f"could not write {path}")
    print(f"screenshot: {os.path.abspath(path)}  ({pm.width()}x{pm.height()})", flush=True)


def _size(text: str):
    try:
        w, h = (int(x) for x in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT, e.g. 1080x720")
    return w, h


def _hex(text: str):
    h = fx.normalize_hex(text)
    if h is None:
        raise argparse.ArgumentTypeError("expected a colour like #7b5cff")
    return h


def _parse(argv):
    ap = argparse.ArgumentParser(prog="razer-headset-control",
                                 description="Barracuda X Chroma audio console")
    ap.add_argument("--demo", action="store_true", help="fake core payloads; no headset needed")
    ap.add_argument("--screenshot", metavar="PNG", help="render one page offscreen to PNG and exit")
    ap.add_argument("--screenshot-all", metavar="DIR", help="render every page into DIR and exit")
    ap.add_argument("--page", default="audio", choices=PAGE_KEYS, help="page for --screenshot")
    ap.add_argument("--size", type=_size, default=(1080, 720), help="window size, WxH")
    ap.add_argument("--settle", type=int, default=1200, help="ms to wait before a screenshot")
    demo = ap.add_argument_group("demo options (with --demo)")
    demo.add_argument("--charging", action="store_true", help="demo headset is charging")
    demo.add_argument("--bluetooth", action="store_true", help="demo link is Bluetooth")
    demo.add_argument("--lights-off", action="store_true", help="demo lights are off")
    demo.add_argument("--offline", action="store_true", help="demo headset does not answer")
    demo.add_argument("--color", type=_hex, default=None, help="demo Chroma colour, e.g. #ff3b3b")
    demo.add_argument("--eq", choices=fx.EQ_MODES, default="music", help="demo sound profile")
    return ap.parse_known_args(argv)


def main(argv=None):
    args, qt_args = _parse(sys.argv[1:] if argv is None else argv)
    shooting = bool(args.screenshot or args.screenshot_all)
    if shooting:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

    app = QApplication([sys.argv[0]] + qt_args)
    theme.install(app)
    app.setWindowIcon(app_icon())

    if args.demo:
        core = DemoCore(frozen=shooting, charging=args.charging, bluetooth=args.bluetooth,
                        offline=args.offline, lights=not args.lights_off, eq=args.eq)
        backend = HeadsetBackend(demo=core, frozen=shooting, demo_color=args.color or "#7b5cff")
    else:
        backend = HeadsetBackend(frozen=shooting)
    win = MainWindow(backend, frozen=shooting)
    win.resize(*args.size)
    win.show()
    backend.start()

    if shooting:
        if args.screenshot_all:
            for i, (name, _icon, _key) in enumerate(PAGES):
                _shoot(app, win, i, os.path.join(args.screenshot_all, f"{i + 1:02d}-{name.lower()}.png"),
                       args.settle)
        else:
            _shoot(app, win, PAGE_KEYS.index(args.page), args.screenshot, args.settle)
        win.close()
        return 0
    return app.exec()
