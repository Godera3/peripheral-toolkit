"""The four pages. Each talks to the Backend only: it renders what the daemon
reports and turns user input into backend calls."""

from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QAbstractButton, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import fx, theme
from .backend import ZONE_NAMES, Backend, action_of, with_action
from .instruments import DpiGauge, DpiStepper
from .kit import (AL_C, AL_L, AL_R, Button, Card, Chip, Dropdown, Label, Page,
                  SegmentedControl, StatusLight, Tween, draw_text)
from .modal import ConfirmModal
from .theme import (ACCENT, ACCENT_HI, AMBER, CARD_HOVER, DUR, DUR_FAST, GREEN, HAIR,
                    HAIR_STRONG, INSET, RAISED, RED, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc)


# ═════════════════════════════ DPI ═════════════════════════════


class DpiPage(Page):
    key, title = "dpi", "DPI"
    preview = pyqtSignal(int)        # value under the user's hand, before it is sent

    def __init__(self, backend: Backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._device = None
        self._expect = None           # value this page asked for, awaiting echo
        self._saving = False
        self._send = QTimer(self)     # stepper debounce
        self._send.setSingleShot(True)
        self._send.setInterval(380)
        self._send.timeout.connect(lambda: self._apply(self.stepper.value()))

        lay = self.scrolled_root()
        head = self.header("Sensitivity", "Drag the dial or step precisely")
        self.state = Chip("Waiting", "neutral", dot=True)
        head.add_right(self.state)
        lay.addWidget(head)

        dial = Card("", hero=True, pad=(14, 8, 14, 14))
        self.gauge = DpiGauge()
        self.gauge.setMaximumHeight(330)
        dial.body().addWidget(self.gauge, 1)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.stepper = DpiStepper()
        self.save_btn = Button("Save to mouse", "primary", "save")
        row.addStretch(1)
        row.addWidget(self.stepper)
        row.addWidget(self.save_btn)
        row.addStretch(1)
        dial.body().addLayout(row)
        hint = Label("Applies instantly. Save to mouse makes it persist.", "sub", wrap=True)
        hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        dial.body().addWidget(hint)
        lay.addWidget(dial, 1)

        lod = Card("", pad=(14, 8, 14, 8))
        self.lod = SegmentedControl([("low", "Low"), ("medium", "Medium"), ("high", "High")])
        self.lod.setEnabled(False)
        lr = QHBoxLayout()
        lr.setSpacing(10)
        lr.addWidget(Label("Lift-off", "caption"))
        lr.addWidget(self.lod)
        note = Label("No daemon method", "sub", wrap=True)
        lr.addWidget(note, 1)
        lod.body().addLayout(lr)
        lay.addWidget(lod)

        self.gauge.changed.connect(self._on_preview)
        self.gauge.committed.connect(self._apply)
        self.stepper.valueChanged.connect(self._on_step)
        self.save_btn.clicked.connect(self._save)
        backend.dpi.connect(self._on_dpi)
        backend.presets.connect(self.gauge.set_presets)
        backend.result.connect(self._on_result)
        self.set_connected(False)

    def set_connected(self, on: bool):
        for w in (self.gauge, self.stepper, self.save_btn):
            w.setEnabled(on)
        if not on:
            self._send.stop()
            self._expect, self._saving, self._device = None, False, None
            self.state.set("No mouse", "neutral")

    def _set_stepper(self, v):
        self.stepper.blockSignals(True)
        self.stepper.setValue(v)
        self.stepper.blockSignals(False)

    def _on_preview(self, v):
        self._send.stop()
        self._set_stepper(v)
        self.state.set("Adjusting", "accent")
        self.preview.emit(v)

    def _on_step(self, v):
        self.gauge.set_value(v)
        self.state.set("Adjusting", "accent")
        self.preview.emit(v)
        self._send.start()

    def _apply(self, v):
        self._send.stop()
        self._expect = int(v)
        self.backend.set_dpi(int(v))

    def _save(self):
        self._send.stop()
        v = self.stepper.value()
        self._expect, self._saving = v, True
        self.backend.set_dpi_persistent(v)

    def _on_dpi(self, v):
        first = self._device is None
        changed = v != self._device
        self._device = v
        if self._send.isActive():          # the user is still stepping
            return
        self.gauge.set_value(v)
        self._set_stepper(v)
        if first:
            self.state.set("On mouse", "neutral")
        elif changed and v != self._expect:
            self.state.set("Changed on mouse", "neutral")

    def _on_result(self, op, ok, _msg):
        if op == "SetDPI":
            self.state.set("Live, not saved" if ok else "Write failed", "warn" if ok else "bad")
        elif op == "SetDPIPersistent":
            self._saving = False
            self.state.set("Saved on mouse" if ok else "Save failed", "ok" if ok else "bad")
        else:
            return
        if not ok:
            self._expect = None
            if self._device is not None:   # fall back to what the mouse really has
                self.gauge.set_value(self._device)
                self._set_stepper(self._device)
                self.preview.emit(self._device)


# ═════════════════════════════ buttons ═════════════════════════════


class _ButtonRow(QAbstractButton):
    H = 30

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.key = key
        self._action = "—"
        self._staged = None
        self._hov = Tween(self, 0.0, DUR_FAST)
        self._sel = Tween(self, 0.0, DUR)
        self._f = theme.font("body", 12.5, theme.W_SEMI)
        self._fa = theme.font("body", 12.5, theme.W_REG)
        self.setFixedHeight(self.H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self) -> QSize:
        return QSize(280, self.H)

    def set_state(self, action: str, staged):
        self._action, self._staged = action, staged
        self.update()

    def set_selected(self, on: bool):
        self._sel.to(1.0 if on else 0.0)

    def enterEvent(self, e):
        self._hov.to(1.0)

    def leaveEvent(self, e):
        self._hov.to(0.0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        h, s = self._hov.value, self._sel.value
        p.setPen(QPen(mix(mix(HAIR, HAIR_STRONG, h), ACCENT, s * 0.8), 1.0))
        p.setBrush(mix(mix(INSET, CARD_HOVER, h), qc(ACCENT, 30), s))
        p.drawRoundedRect(r, theme.RADIUS_CTRL, theme.RADIUS_CTRL)
        if self.hasFocus():
            p.setPen(QPen(qc(ACCENT_HI, 170), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 6, 6)
        name = ZONE_NAMES.get(self.key, self.key)
        draw_text(p, QRectF(12, 0, 120, self.height()), name, self._f, mix(TEXT, ACCENT_HI, s), AL_L)
        room = self.width() - 146
        fm = QFontMetrics(self._fa)
        if self._staged is None:
            txt, col = self._action, mix(TEXT_DIM, TEXT, h)
        else:
            txt, col = f"{self._action}  →  {self._staged}", QColor(AMBER)
        draw_text(p, QRectF(134, 0, room, self.height()),
                  fm.elidedText(txt, Qt.TextElideMode.ElideMiddle, int(room)), self._fa, col, AL_R)


class ButtonsPage(Page):
    key, title = "buttons", "Buttons"
    selected = pyqtSignal(str)
    labels = pyqtSignal(dict)        # zone -> text for the mouse hero

    def __init__(self, backend: Backend, modal: ConfirmModal, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.modal = modal
        self._entries = []
        self._staged: dict = {}       # zone -> (display, token)
        self._rows: dict[str, _ButtonRow] = {}
        self._current = ""
        self._writing = False
        self._connected = False
        self._asking = False

        lay = self.scrolled_root(spacing=10)
        head = self.header("Buttons", "Pick a button, then choose what it does")
        self.count = Chip("No changes", "neutral")
        head.add_right(self.count)
        lay.addWidget(head)

        card = Card("Assignments", pad=(14, 10, 14, 12))
        self.list_lay = QVBoxLayout()
        self.list_lay.setSpacing(3)
        card.body().addLayout(self.list_lay)
        self.empty = Label("The daemon has not reported any buttons.", "sub", wrap=True)
        card.body().addWidget(self.empty)
        lay.addWidget(card)

        edit = Card("", pad=(14, 10, 14, 10))
        pick = QHBoxLayout()
        pick.setSpacing(12)
        self.sel_name = Label("Nothing selected", "heading")
        self.sel_name.setMinimumWidth(130)
        self.combo = Dropdown()
        pick.addWidget(self.sel_name)
        pick.addWidget(self.combo, 1)
        edit.body().addLayout(pick)
        lay.addWidget(edit)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.hint = Label("Nothing is written until you confirm.", "sub", wrap=True)
        row.addWidget(self.hint, 1)
        self.discard_btn = Button("Discard", "quiet")
        self.write_btn = Button("Review and write", "primary", "save")
        row.addWidget(self.discard_btn)
        row.addWidget(self.write_btn)
        lay.addLayout(row)
        lay.addStretch(1)

        self.combo.currentIndexChanged.connect(self._on_choice)
        self.discard_btn.clicked.connect(self._discard)
        self.write_btn.clicked.connect(self._review)
        modal.confirmed.connect(self._write)
        modal.closed.connect(self._modal_closed)
        backend.buttons.connect(self._on_buttons)
        backend.result.connect(self._on_result)
        self._refresh()

    def set_connected(self, on: bool):
        self._connected = on
        if not on:
            self._writing = False
            self._staged.clear()
            if self._asking:
                self.modal.dismiss()
        self._refresh()

    def _entry(self, key):
        return next((e for e in self._entries if e.key == key), None)

    # ── daemon → page ──
    def _on_buttons(self, entries):
        if self._asking:              # what was reviewed is no longer current
            self.modal.dismiss()
            self.notify("Button map changed on the mouse, review again", "warn")
        self._entries = list(entries)
        keys = [e.key for e in self._entries]
        if keys != list(self._rows):
            for r in self._rows.values():
                self.list_lay.removeWidget(r)
                r.deleteLater()
            self._rows = {}
            for e in self._entries:
                r = _ButtonRow(e.key)
                r.clicked.connect(lambda _c=False, k=e.key: self.select(k))
                self.list_lay.addWidget(r)
                self._rows[e.key] = r
        for k in list(self._staged):
            e = self._entry(k)
            if e is None or action_of(e.raw) == self._staged[k][1]:
                del self._staged[k]
        if self._current not in self._rows:
            self._current = keys[0] if keys else ""
        self.select(self._current, announce=False)

    # ── selection + editing ──
    def select(self, key: str, announce: bool = True):
        if key not in self._rows:
            return self._refresh()
        self._current = key
        for k, r in self._rows.items():
            r.set_selected(k == key)
        self._fill_combo()
        self._refresh()
        if announce:
            self.selected.emit(key)

    def current_key(self) -> str:
        return self._current

    def _fill_combo(self):
        e = self._entry(self._current)
        self.combo.blockSignals(True)
        self.combo.clear()
        if e is not None:
            want = self._staged.get(e.key, (None, action_of(e.raw)))[1]
            choices = list(e.choices)
            if all(tok != action_of(e.raw) for _d, tok in choices):
                choices.insert(0, (e.action, action_of(e.raw)))
            for i, (disp, tok) in enumerate(choices):
                self.combo.addItem(disp, tok)
                if tok == want:
                    self.combo.setCurrentIndex(i)
        self.combo.blockSignals(False)
        self.combo.update()

    def _on_choice(self, _i):
        e = self._entry(self._current)
        if e is None:
            return
        tok = self.combo.currentData()
        if tok == action_of(e.raw):
            self._staged.pop(e.key, None)
        else:
            self._staged[e.key] = (self.combo.currentText(), tok)
        self._refresh()

    def _discard(self):
        self._staged.clear()
        self._fill_combo()
        self._refresh()

    def _refresh(self):
        labels = {}
        for e in self._entries:
            st = self._staged.get(e.key)
            row = self._rows.get(e.key)
            if row is not None:
                row.set_state(e.action, st[0] if st else None)
                row.setEnabled(self._connected)
            labels[e.key] = f"{st[0]} *" if st else e.action
        self.labels.emit(labels)
        e = self._entry(self._current)
        self.sel_name.setText(ZONE_NAMES.get(e.key, e.label) if e else "Nothing selected")
        self.empty.setVisible(not self._entries)
        usable = self._connected and not self._writing
        self.combo.setEnabled(usable and e is not None and self.combo.count() > 1)
        n = len(self._staged)
        if self._writing:
            self.count.set("Writing", "accent")
        else:
            self.count.set(f"{n} pending" if n else "No changes", "warn" if n else "neutral")
        self.write_btn.setEnabled(usable and n > 0)
        self.discard_btn.setEnabled(usable and n > 0)

    # ── writing ──
    def _new_entries(self):
        out = []
        for e in self._entries:
            st = self._staged.get(e.key)
            if st:
                e = type(e)(e.key, e.label, st[0], with_action(e.raw, st[1]), e.choices)
            out.append(e)
        return out

    def _review(self):
        if not (self._staged and self._connected) or self._writing:
            return
        new = self._new_entries()
        ok, why = fx.map_is_writable([action_of(e.raw) for e in new])
        if not ok:
            return self.notify(why, "bad")
        lines = [f"{ZONE_NAMES.get(e.key, e.label)}:   {e.action}  →  {self._staged[e.key][0]}"
                 for e in self._entries if e.key in self._staged]
        self._asking = True
        def left_clicks(entries):
            return any("left" in str(e.action).lower() for e in entries)
        note = "This replaces the button map stored on the mouse."
        if left_clicks(self._entries) and not left_clicks(new):
            note = "Careful: after this, no button will left-click."
        self.modal.ask("Write button map to the mouse?", note,
                       "\n".join(lines), self.backend.payload_preview(new), "Write map")

    def _modal_closed(self):
        # deferred: `closed` fires before `confirmed`
        QTimer.singleShot(0, lambda: setattr(self, "_asking", False))

    def _write(self):
        if not self._asking or not self._staged or not self._connected or self._writing:
            return
        self._writing = True
        new = self._new_entries()
        self._asking = False
        self._refresh()
        self.backend.set_button_map(new)

    def _on_result(self, op, ok, _msg):
        if op != "SetButtonMap":
            return
        self._writing = False
        if ok:
            self._staged.clear()
            self._fill_combo()
        self._refresh()


# ═════════════════════════════ profiles ═════════════════════════════


class _ProfileCard(QAbstractButton):
    H = 62

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile = None
        self._hov = Tween(self, 0.0, DUR_FAST)
        self._act = Tween(self, 0.0, DUR)
        self._halo = Tween(self, 0.0, 560)
        self._pending = False
        self.setFixedHeight(self.H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self) -> QSize:
        return QSize(280, self.H)

    def set_profile(self, prof):
        was = self.profile is not None and self.profile.active
        first = self.profile is None
        self.profile = prof
        self._pending = False
        if first or not self.isVisible():
            self._act.jump(1.0 if prof.active else 0.0)
        else:
            self._act.to(1.0 if prof.active else 0.0)
            if prof.active and not was:
                self._halo.run_once(560, QEasingCurve.Type.OutCubic)
        self.update()

    def set_pending(self, on: bool):
        self._pending = on
        self.update()

    def enterEvent(self, e):
        self._hov.to(1.0)

    def leaveEvent(self, e):
        self._hov.to(0.0)

    def paintEvent(self, event):
        prof = self.profile
        if prof is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        h, a = self._hov.value, self._act.value
        halo = self._halo.value
        if 0.0 < halo < 1.0:
            p.setPen(QPen(qc(ACCENT, int(170 * fx.pulse(halo))), 3.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 11, 11)
        g = QLinearGradient(r.left(), 0, r.right(), 0)
        g.setColorAt(0.0, mix(mix(INSET, CARD_HOVER, h), qc(ACCENT, 52), a))
        g.setColorAt(1.0, mix(mix(INSET, CARD_HOVER, h), qc(ACCENT, 10), a))
        p.setPen(QPen(mix(mix(HAIR, HAIR_STRONG, h), ACCENT, a), 1.0))
        p.setBrush(g)
        p.drawRoundedRect(r, 11, 11)
        if self.hasFocus():
            p.setPen(QPen(qc(ACCENT_HI, 170), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(3, 3, -3, -3), 8, 8)
        badge = QRectF(14, r.center().y() - 17, 34, 34)
        p.setPen(QPen(mix(HAIR_STRONG, ACCENT, a), 1.0))
        p.setBrush(mix(RAISED, ACCENT, a))
        p.drawRoundedRect(badge, 9, 9)
        draw_text(p, badge, str(prof.index + 1), theme.font("display", 18, theme.W_BOLD),
                  mix(TEXT, theme.ACCENT_INK, a), AL_C)
        tag_w = 74
        room = self.width() - 62 - tag_w - 12
        nf = theme.font("body", 13.5, theme.W_SEMI)
        draw_text(p, QRectF(60, r.top() + 10, room, 20),
                  QFontMetrics(nf).elidedText(prof.name, Qt.TextElideMode.ElideRight, int(room)), nf, TEXT, AL_L)
        meta = [f"{prof.dpi} DPI" if prof.dpi else "", f"{prof.rate} Hz" if prof.rate else ""]
        draw_text(p, QRectF(60, r.top() + 31, room, 16), "  ·  ".join(m for m in meta if m) or "Stored on mouse",
                  theme.font("mono", 10.5, theme.W_REG), TEXT_DIM, AL_L)
        tag = QRectF(self.width() - tag_w - 14, r.center().y() - 10, tag_w, 20)
        if self._pending:
            draw_text(p, tag, "SWITCHING", theme.font("mono", 9.5, theme.W_SEMI, 1.0), ACCENT_HI, AL_R)
        elif prof.active:
            draw_text(p, tag, "ACTIVE", theme.font("mono", 9.5, theme.W_SEMI, 1.4), ACCENT_HI, AL_R)
        elif h > 0.01:
            draw_text(p, tag, "ACTIVATE", theme.font("mono", 9.5, theme.W_SEMI, 1.0),
                      qc(TEXT_DIM, int(255 * h)), AL_R)


class ProfilesPage(Page):
    key, title = "profiles", "Profiles"
    active_name = pyqtSignal(str)

    def __init__(self, backend: Backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._cards: list[_ProfileCard] = []
        self._connected = False

        lay = self.scrolled_root(spacing=10)
        head = self.header("Onboard profiles", "Stored on the mouse; click one to use it")
        self.chip = Chip("0 slots", "neutral")
        head.add_right(self.chip)
        lay.addWidget(head)
        self.warn = Label("The mouse is in host mode, so the onboard profile may not apply "
                          "until you switch back to onboard.", "sub", color=AMBER, wrap=True)
        self.warn.hide()
        lay.addWidget(self.warn)
        self.list_lay = QVBoxLayout()
        self.list_lay.setSpacing(8)
        lay.addLayout(self.list_lay)
        self.empty = Card("No profiles")
        self.empty.body().addWidget(Label("The daemon has not reported any onboard profiles.", "sub", wrap=True))
        lay.addWidget(self.empty)
        lay.addStretch(1)

        backend.profiles.connect(self._on_profiles)
        backend.mode.connect(lambda m: self.warn.setVisible(m == "host"))
        backend.result.connect(self._on_result)

    def set_connected(self, on: bool):
        self._connected = on
        for c in self._cards:
            c.setEnabled(on)
            if not on:
                c.set_pending(False)

    def _on_profiles(self, profiles):
        while len(self._cards) > len(profiles):
            c = self._cards.pop()
            self.list_lay.removeWidget(c)
            c.deleteLater()
        while len(self._cards) < len(profiles):
            c = _ProfileCard()
            c.clicked.connect(lambda _x=False, c=c: self._pick(c))
            c.setEnabled(self._connected)
            self.list_lay.addWidget(c)
            self._cards.append(c)
        for c, prof in zip(self._cards, profiles):
            c.set_profile(prof)
        self.empty.setVisible(not profiles)
        self.chip.set(f"{len(profiles)} slot{'s' if len(profiles) != 1 else ''}")
        act = next((p for p in profiles if p.active), None)
        self.active_name.emit(act.name if act else "")

    def _pick(self, card):
        if card.profile is None or card.profile.active:
            return
        card.set_pending(True)
        self.backend.set_active_profile(card.profile.index)

    def _on_result(self, op, ok, _msg):
        if op == "SetActiveProfile" and not ok:
            for c in self._cards:
                c.set_pending(False)


# ═════════════════════════════ status ═════════════════════════════


class _KeyValues(QWidget):
    """Ruled two-column readout."""

    ROW = 26

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[tuple[str, str]] = []
        self._k = theme.font("body", 12, theme.W_REG)
        self._v = theme.font("mono", 11.5, theme.W_MED)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_rows(self, rows):
        self._rows = [(str(k), str(v)) for k, v in rows]
        self.setFixedHeight(max(1, len(self._rows)) * self.ROW)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fk, fv = QFontMetrics(self._k), QFontMetrics(self._v)
        for i, (k, v) in enumerate(self._rows):
            y = i * self.ROW
            if i:
                p.setPen(QPen(QColor(HAIR), 1.0))
                p.drawLine(QPointF(0, y + 0.5), QPointF(self.width(), y + 0.5))
            kw = min(fk.horizontalAdvance(k), int(self.width() * 0.45))
            draw_text(p, QRectF(0, y, kw + 2, self.ROW),
                      fk.elidedText(k, Qt.TextElideMode.ElideRight, kw + 2), self._k, TEXT_DIM, AL_L)
            room = self.width() - kw - 16
            draw_text(p, QRectF(kw + 16, y, room, self.ROW),
                      fv.elidedText(v, Qt.TextElideMode.ElideMiddle, int(room)), self._v, TEXT, AL_R)


_INFO_NAMES = {"name": "Device", "firmware": "Firmware", "fw": "Firmware", "protocol": "Protocol",
               "connection": "Connection", "serial": "Serial", "model": "Model"}


class StatusPage(Page):
    key, title = "status", "Status"

    def __init__(self, backend: Backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._live = {"Battery": "—", "Sensitivity": "—", "Mode": "—", "Active profile": "—"}
        self._info: dict = {}

        lay = self.scrolled_root(spacing=10)
        lay.addWidget(self.header("Status", "Connection and device details"))

        conn = Card("Connection", pad=(16, 12, 16, 14))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.light = StatusLight(TEXT_FAINT)
        self.conn_text = Label("Connecting", "strong")
        self.refresh_btn = Button("Refresh", "ghost", "refresh")
        row.addWidget(self.light)
        row.addWidget(self.conn_text, 1)
        row.addWidget(self.refresh_btn)
        conn.body().addLayout(row)
        self.detail = Label("", "mono", wrap=True)
        conn.body().addWidget(self.detail)
        lay.addWidget(conn)

        dev = Card("Device", pad=(16, 12, 16, 12))
        self.dev_rows = _KeyValues()
        dev.body().addWidget(self.dev_rows)
        lay.addWidget(dev)

        live = Card("Right now", pad=(16, 12, 16, 12))
        self.live_rows = _KeyValues()
        live.body().addWidget(self.live_rows)
        lay.addWidget(live)
        lay.addStretch(1)

        self.refresh_btn.clicked.connect(self._reload)
        backend.connection.connect(self._on_connection)
        backend.info.connect(self._on_info)
        backend.battery.connect(lambda p, c: self._set("Battery", f"{p}%" + (", charging" if c else "")))
        backend.dpi.connect(lambda v: self._set("Sensitivity", f"{v} DPI"))
        backend.mode.connect(lambda m: self._set("Mode", m.title()))
        backend.profiles.connect(lambda ps: self._set(
            "Active profile", next((p.name for p in ps if p.active), "—")))
        self.dev_rows.set_rows([("Device", "—")])
        self.live_rows.set_rows(self._live.items())

    def set_connected(self, on: bool):
        if not on:
            self._live = dict.fromkeys(self._live, "—")
            self.live_rows.set_rows(self._live.items())
            self.dev_rows.set_rows([("Device", "—")])

    def _reload(self):
        # start() re-runs discovery when the daemon was not there the first time
        if self._connected_flag:
            self.backend.refresh()
        else:
            self.backend.start()

    _connected_flag = False

    def _on_connection(self, ok, detail):
        self._connected_flag = ok
        self.light.set_state(GREEN if ok else RED)
        self.conn_text.setText("Daemon connected" if ok else "Not connected")
        self.detail.setText(detail)

    def _on_info(self, info):
        rows = [(_INFO_NAMES.get(k.lower(), k.replace("_", " ").capitalize()), v) for k, v in info.items()]
        self.dev_rows.set_rows(rows or [("Device", "—")])

    def _set(self, key, value):
        self._live[key] = value
        self.live_rows.set_rows(self._live.items())
