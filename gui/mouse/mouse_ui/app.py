"""Window shell: sidebar, telemetry rail, mouse hero, page host, status strip,
and the command line."""

from __future__ import annotations

import argparse
import os
import sys
import time

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QColor, QFontMetrics, QIcon, QKeySequence, QLinearGradient, QPainter,
                         QPen, QPixmap, QShortcut)
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QSizePolicy, QVBoxLayout, QWidget

from . import fx, theme
from .backend import DBusBackend, DemoBackend
from .icons import draw_icon
from .instruments import BatteryRing, MiniDial, ModeBadge, PresetChips
from .kit import AL_L, AL_R, Chip, Label, StatusLight, Tween, draw_text
from .modal import ConfirmModal
from .mouse_hero import MouseHero
from .pages import ButtonsPage, DpiPage, ProfilesPage, StatusPage
from .theme import (ACCENT, ACCENT_HI, ACCENT_LO, BG, GREEN, HAIR, RED, SURFACE, TEXT, TEXT_DIM,
                    TEXT_FAINT, mix, qc)

PAGES = (("DPI", "gauge", "dpi"), ("Buttons", "mouse", "buttons"),
         ("Profiles", "layers", "profiles"), ("Status", "info", "status"))
PAGE_KEYS = [k for _n, _i, k in PAGES]

PANEL_W = 452
RAIL_H = 94


# ═════════════════════════════ sidebar ═════════════════════════════


class Sidebar(QWidget):
    selected = pyqtSignal(int)

    ITEM_H, GAP, TOP = 42, 4, 96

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

        # brand: our own glyph, no vendor artwork
        badge = QRectF(18, 20, 34, 34)
        g = QLinearGradient(0, badge.top(), 0, badge.bottom())
        g.setColorAt(0.0, QColor(ACCENT_HI))
        g.setColorAt(1.0, QColor(ACCENT_LO))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(ACCENT, 50))
        p.drawRoundedRect(badge.adjusted(-3, -3, 3, 3), 11, 11)
        p.setBrush(g)
        p.drawRoundedRect(badge, 9, 9)
        draw_icon(p, "mouse", badge.adjusted(6, 6, -6, -6), theme.ACCENT_INK, 2.0)
        draw_text(p, QRectF(62, 18, w - 66, 20), "SUPERLIGHT",
                  theme.font("display", 17, theme.W_BOLD, 1.0), TEXT, AL_L)
        draw_text(p, QRectF(62, 37, w - 66, 16), "CONTROL",
                  theme.font("body", 9.5, theme.W_BOLD, 2.4), TEXT_DIM, AL_L)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(18, 76, w - 18, 76)

        fr = self._rect(0, self._pos.value)
        p.setPen(Qt.PenStyle.NoPen)
        wash = QLinearGradient(fr.left(), 0, fr.right(), 0)
        wash.setColorAt(0.0, qc(ACCENT, 44))
        wash.setColorAt(1.0, qc(ACCENT, 6))
        p.setBrush(wash)
        p.drawRoundedRect(fr, 9, 9)
        p.setBrush(qc(ACCENT_HI, 70))
        p.drawRoundedRect(QRectF(fr.left() - 4, fr.top() + 9, 8, fr.height() - 18), 4, 4)
        p.setBrush(QColor(ACCENT_HI))
        p.drawRoundedRect(QRectF(fr.left() - 1, fr.top() + 10, 3.2, fr.height() - 20), 1.6, 1.6)

        nf = theme.font("body", 13.5, theme.W_SEMI, 0.2)
        kf = theme.font("mono", 9.5, theme.W_REG)
        for i, (name, icon, _k) in enumerate(PAGES):
            r = self._rect(i)
            near = max(0.0, 1.0 - abs(self._pos.value - i))
            hov = self._hov[i].value
            if hov > 0.01 and near < 0.99:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc("#ffffff", int(10 * hov)))
                p.drawRoundedRect(r, 9, 9)
            col = mix(mix(TEXT_DIM, TEXT, hov), TEXT, near)
            icol = mix(mix(TEXT_DIM, TEXT, hov), ACCENT_HI, near)
            draw_icon(p, icon, QRectF(r.left() + 14, r.center().y() - 9, 18, 18), icol, 1.7)
            draw_text(p, QRectF(r.left() + 44, r.top(), r.width() - 70, r.height()), name, nf, col, AL_L)
            draw_text(p, QRectF(r.right() - 34, r.top(), 26, r.height()), f"^{i + 1}", kf, TEXT_FAINT, AL_R)

        if self.hasFocus():
            p.setPen(QPen(qc(ACCENT_HI, 130), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self._rect(self._index).adjusted(-1, -1, 1, 1), 9, 9)

        f = theme.font("mono", 9.5, theme.W_REG)
        draw_text(p, QRectF(20, h - 44, w - 30, 14), "HID++ 2.0", f, TEXT_FAINT, AL_L)
        draw_text(p, QRectF(20, h - 29, w - 30, 14), "via D-Bus daemon", f, TEXT_FAINT, AL_L)


# ═════════════════════════════ telemetry rail ═════════════════════════════


class _DeviceName(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._name, self._fw, self._on = "No device", "waiting for daemon", False
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set(self, name, fw):
        self._name, self._fw = name, fw
        self.update()

    def set_connected(self, on):
        self._on = on
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(220, 60)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, mid = self.width(), self.height() / 2
        draw_text(p, QRectF(0, mid - 36, w, 14), "DEVICE", theme.font("body", 9.5, theme.W_BOLD, 1.8),
                  TEXT_FAINT, AL_L)
        nf = theme.font("display", 19, theme.W_BOLD, 0.4)
        lines = [self._name]
        if QFontMetrics(nf).horizontalAdvance(self._name) > w:      # wrap once, at a space
            words = self._name.split()
            for cut in range(len(words) - 1, 0, -1):
                head = " ".join(words[:cut])
                if QFontMetrics(nf).horizontalAdvance(head) <= w:
                    lines = [head, " ".join(words[cut:])]
                    break
        y = mid - (22 if len(lines) == 2 else 16)
        for line in lines:
            draw_text(p, QRectF(0, y, w, 20), QFontMetrics(nf).elidedText(line, Qt.TextElideMode.ElideRight, w),
                      nf, TEXT if self._on else TEXT_DIM, AL_L)
            y += 20
        mf = theme.font("mono", 10, theme.W_REG)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(GREEN if self._on else RED))
        p.drawEllipse(QPointF(3.5, y + 11), 3.2, 3.2)
        draw_text(p, QRectF(13, y + 3, w - 13, 16),
                  QFontMetrics(mf).elidedText(self._fw, Qt.TextElideMode.ElideRight, w - 13), mf, TEXT_DIM, AL_L)


class Rail(QWidget):
    preset_chosen = pyqtSignal(int)
    mode_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(RAIL_H)
        self._cuts: list[QWidget] = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 8, 16, 8)
        lay.setSpacing(0)

        self.device = _DeviceName()
        lay.addWidget(self.device, 1)

        def cell():
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(10, 0, 8, 0)
            row.setSpacing(10)
            lay.addWidget(box)
            self._cuts.append(box)
            return row

        def column(row, title, widget):
            col = QVBoxLayout()
            col.setSpacing(4)
            col.addStretch(1)
            col.addWidget(Label(title, "caption"))
            col.addWidget(widget)
            col.addStretch(1)
            row.addLayout(col)

        batt = cell()
        self.ring = BatteryRing(60)
        batt.addWidget(self.ring)
        self.batt_text = Label("—", "mono")
        self.batt_text.setFixedWidth(68)
        self.batt_col = QWidget()           # dropped when the window is narrow
        bl = QVBoxLayout(self.batt_col)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        bl.addStretch(1)
        bl.addWidget(Label("Battery", "caption"))
        bl.addWidget(self.batt_text)
        bl.addStretch(1)
        batt.addWidget(self.batt_col)

        dpi = cell()
        self.dial = MiniDial(74)
        dpi.addWidget(self.dial)
        self.chips = PresetChips()
        self.chips.setMinimumWidth(210)
        column(dpi, "Presets", self.chips)

        mode = cell()
        self.badge = ModeBadge()
        column(mode, "Mode", self.badge)

        self.chips.chosen.connect(self.preset_chosen)
        self.badge.requested.connect(self.mode_requested)

    def set_battery(self, pct, charging):
        self.ring.set_battery(pct, charging)
        self.batt_text.setText("charging" if charging else "low" if pct <= fx.BATT_WARN else "unplugged")

    def set_dpi(self, v):
        self.dial.set_value(v)
        self.chips.set_value(v)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.batt_col.setVisible(self.width() >= 880)

    def set_connected(self, on):
        self.device.set_connected(on)
        self.chips.setEnabled(on)
        self.badge.setEnabled(on)
        self.dial.setEnabled(on)
        if not on:
            self.ring.set_unknown()
            self.badge.set_unknown()
            self.batt_text.setText("—")

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(SURFACE))
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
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
        self._timer.timeout.connect(lambda: self.msg.setText(""))

    def set_link(self, ok: bool, detail: str):
        self.light.set_state(GREEN if ok else RED)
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
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        backend.setParent(self)
        self.setWindowTitle("Logitech Mouse Control")
        self.setMinimumSize(980, 640)
        self.resize(1080, 720)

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
        self.hero = MouseHero()
        body.addWidget(self.hero, 1)
        self.host = PageHost()
        self.host.setFixedWidth(PANEL_W)
        body.addWidget(self.host)
        self.strip = StatusStrip(backend.is_demo)
        outer.addWidget(self.strip)

        self.modal = ConfirmModal(central)
        self.dpi_page = DpiPage(backend)
        self.buttons_page = ButtonsPage(backend, self.modal)
        self.profiles_page = ProfilesPage(backend)
        self.status_page = StatusPage(backend)
        for page in (self.dpi_page, self.buttons_page, self.profiles_page, self.status_page):
            self.host.add(page)

        self._wire()
        self.switch_to(0, animate=False)

    def _wire(self):
        b = self.backend
        self.sidebar.selected.connect(self.switch_to)
        for i in range(len(PAGES)):
            sc = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(lambda i=i: self.switch_to(i))

        b.connection.connect(self._on_connection)
        b.battery.connect(self.rail.set_battery)
        b.dpi.connect(self.rail.set_dpi)
        b.dpi.connect(self.hero.set_dpi)
        b.presets.connect(self.rail.chips.set_presets)
        b.mode.connect(self.rail.badge.set_mode)
        b.info.connect(self._on_info)
        b.result.connect(self._on_result)

        self.rail.preset_chosen.connect(self.dpi_page._apply)
        self.rail.mode_requested.connect(b.set_mode)
        self.dpi_page.preview.connect(self.hero.set_dpi)
        self.buttons_page.labels.connect(self.hero.set_button_labels)
        self.buttons_page.selected.connect(self.hero.set_selected)
        self.profiles_page.active_name.connect(self.hero.set_profile_text)
        self.hero.zone_clicked.connect(self._on_zone)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # a narrow window takes the space from the page, not from the mouse
        self.host.setFixedWidth(PANEL_W if event.size().width() >= 1040 else PANEL_W - 28)

    def switch_to(self, index: int, animate: bool = True):
        if self.modal.is_open() or index == self.host.index:
            return
        key = PAGE_KEYS[index]
        self.sidebar.set_index(index, animate)
        self.host.set_index(index, animate)
        self.hero.set_focus_page(key)
        self.hero.set_selected(self.buttons_page.current_key() if key == "buttons" else "")

    def _on_zone(self, zone: str):
        if zone == "sensor":
            return self.switch_to(PAGE_KEYS.index("dpi"))
        self.switch_to(PAGE_KEYS.index("buttons"))
        self.buttons_page.select(zone)

    def _on_connection(self, ok: bool, detail: str):
        self.strip.set_link(ok, detail)
        self.hero.set_connected(ok)
        self.rail.set_connected(ok)
        if not ok:
            self.rail.device.set("No device", "daemon unavailable")
        for page in (self.dpi_page, self.buttons_page, self.profiles_page, self.status_page):
            page.set_connected(ok)

    def _on_info(self, info: dict):
        low = {str(k).lower(): v for k, v in info.items()}
        name = next((low[k] for k in ("name", "device", "device_name", "model") if low.get(k)), "Logitech mouse")
        fw = next((low[k] for k in ("firmware", "fw", "fw_version", "firmware_version") if low.get(k)), None)
        self.rail.device.set(str(name), f"FW {fw}" if fw else "connected")

    def _on_result(self, op: str, ok: bool, message: str):
        if op == "SetMode":
            self.rail.badge.set_pending(False)
        self.strip.flash(message if ok else f"{op} failed")
        if not ok:
            self.host.current().notify(message, "bad")
        elif op in ("SetDPIPersistent", "SetButtonMap", "SetActiveProfile", "SetMode"):
            self.host.current().notify(message, "ok")

    def closeEvent(self, event):
        self.backend.shutdown()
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
    p.setBrush(QColor(ACCENT))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 16, 16)
    draw_icon(p, "mouse", QRectF(12, 12, 40, 40), theme.ACCENT_INK, 2.2)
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


def _parse(argv):
    ap = argparse.ArgumentParser(prog="logitech-mouse-control",
                                 description="Logitech G Pro X Superlight 2 SE control")
    ap.add_argument("--demo", action="store_true", help="fake data; no daemon or mouse needed")
    ap.add_argument("--charging", action="store_true", help="demo mouse reports that it is charging")
    ap.add_argument("--screenshot", metavar="PNG", help="render one page offscreen to PNG and exit")
    ap.add_argument("--screenshot-all", metavar="DIR", help="render every page into DIR and exit")
    ap.add_argument("--page", default="dpi", choices=PAGE_KEYS, help="page for --screenshot")
    ap.add_argument("--size", type=_size, default=(1080, 720), help="window size, WxH")
    ap.add_argument("--settle", type=int, default=1400, help="ms to wait before a screenshot")
    return ap.parse_known_args(argv)


def main(argv=None):
    args, qt_args = _parse(sys.argv[1:] if argv is None else argv)
    shooting = bool(args.screenshot or args.screenshot_all)
    if shooting:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

    app = QApplication([sys.argv[0]] + qt_args)
    theme.install(app)
    app.setWindowIcon(app_icon())

    backend = DemoBackend(frozen=shooting, charging=args.charging) if args.demo else DBusBackend()
    win = MainWindow(backend)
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
