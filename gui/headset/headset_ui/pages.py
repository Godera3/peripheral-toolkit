"""The three pages: Audio (sound profile + sidetone), Chroma (colour + lighting),
Device (live state + backend contract). Pages never touch hardware: they call the
backend's enqueue methods and listen to its signals."""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication, QHBoxLayout

from . import fx
from .backend import report_text
from .instruments import (
    ChromaState, ColorWheel, CountLabel, EqGroup, HexField, LadderFader, RgbReadout, Swatches,
)
from .kit import Button, Card, KeyValues, Label, Page, PageHeader, Toggle
from .theme import TEXT


def _center(widget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(widget)
    row.addStretch(1)
    return row


# ═════════════════════════════ audio ═════════════════════════════


class AudioPage(Page):
    key = "audio"
    title = "Audio"

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        lay = self.scrolled_root(2, 2, 12)
        lay.addWidget(PageHeader("Audio", "Sound profile and sidetone"))

        c1 = Card("Sound profile", "01")
        self.eq = EqGroup()
        c1.body().addWidget(self.eq)
        c1.body().addWidget(Label("Curve shapes are illustrative, not measured responses.", "sub", wrap=True))
        lay.addWidget(c1)

        c2 = Card("Sidetone", "02")
        top = QHBoxLayout()
        top.setSpacing(12)
        self.toggle = Toggle("Hear your own voice")
        top.addWidget(self.toggle)
        top.addStretch(1)
        self.count = CountLabel(40, 40, TEXT, "LEVEL")
        top.addWidget(self.count)
        c2.body().addLayout(top)
        self.ladder = LadderFader(40)
        c2.body().addWidget(self.ladder)
        c2.body().addWidget(Label("Shows the level you set. It is not a live microphone meter.", "sub", wrap=True))
        lay.addWidget(c2)
        lay.addStretch(1)

        self.eq.chosen.connect(backend.set_eq)
        self.toggle.clicked.connect(backend.set_sidetone)
        self.ladder.changed.connect(self._dragging)
        self.ladder.released.connect(self._released)
        backend.eq_mode.connect(self._on_eq)
        backend.sidetone.connect(self._on_sidetone)

    def _dragging(self, v: int):
        self.count.set_value(v, animate=False)
        self.backend.set_sidetone_level(v, final=False)

    def _released(self):
        self.backend.set_sidetone_level(self.ladder.value(), final=True)

    def _on_eq(self, mode: str):
        self.eq.set_mode(mode)

    def _on_sidetone(self, on: bool, level: int):
        self.toggle.setChecked(on)
        self.ladder.set_level(level)
        self.ladder.set_dimmed(not on)
        self.count.set_value(level)

    def set_connected(self, ok):
        for w in (self.eq, self.toggle, self.ladder):
            w.setEnabled(bool(ok))


# ═════════════════════════════ chroma ═════════════════════════════


class ChromaPage(Page):
    key = "chroma"
    title = "Chroma"

    def __init__(self, backend, state: ChromaState, apply_color, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.state = state
        lay = self.scrolled_root(2, 2, 12)
        lay.addWidget(PageHeader("Chroma", "Earcup lighting colour"))

        self.card = Card("Colour", "01")
        self.wheel = ColorWheel(state, 204)
        self.card.body().addLayout(_center(self.wheel))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.hex = HexField()
        self.rgb = RgbReadout()
        self.rgb.setMinimumWidth(172)
        row.addWidget(self.hex)
        row.addWidget(self.rgb, 1)
        self.card.body().addLayout(row)
        self.swatches = Swatches(30, 4)
        self.card.body().addLayout(_center(self.swatches))
        lay.addWidget(self.card)

        c2 = Card("Lighting", "02")
        self.lights = Toggle("Earcup lighting")
        c2.body().addWidget(self.lights)
        c2.body().addWidget(Label("The headset shows one static colour. The slow glow on the preview is "
                                  "interface atmosphere only.", "sub", wrap=True))
        lay.addWidget(c2)
        lay.addStretch(1)
        self.edge_cards = (self.card, c2)

        self.wheel.changed.connect(lambda hx: backend.set_color(hx, False))
        self.wheel.released.connect(lambda hx: backend.set_color(hx, True))
        self.hex.committed.connect(apply_color)
        self.swatches.chosen.connect(apply_color)
        self.lights.clicked.connect(backend.set_lights)
        backend.lights.connect(self._on_lights)
        state.changed.connect(self.sync)
        self.sync()

    def sync(self):
        hx = self.state.hex()
        self.hex.set_color(hx)
        self.rgb.set_color(hx)
        self.swatches.set_current(self.state.target())
        edge = self.state.ui()
        for c in self.edge_cards:
            c.set_edge(edge, 1.0)

    def _on_lights(self, on: bool):
        self.lights.setChecked(on)

    def set_connected(self, ok):
        for w in (self.wheel, self.hex, self.swatches, self.lights):
            w.setEnabled(bool(ok))


# ═════════════════════════════ device ═════════════════════════════

_STATUS_SYMBOL = {"ok": "ok", "assumed": "assumed", "unsupported": "unsupported", "missing": "missing"}
_STATUS_KIND = {"ok": "ok", "assumed": "warn", "unsupported": "bad", "missing": "dim"}


class DevicePage(Page):
    key = "device"
    title = "Device"

    def __init__(self, backend, state: ChromaState, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.state = state
        self._report = None
        self._last_error = "none"
        lay = self.scrolled_root(2, 2, 12)
        head = PageHeader("Device", "Live state and diagnostics")
        self.refresh = Button("Refresh", "ghost", "refresh")
        head.add_right(self.refresh)
        lay.addWidget(head)

        c1 = Card("Headset", "01")
        self.live = KeyValues()
        c1.body().addWidget(self.live)
        lay.addWidget(c1)

        c2 = Card("Backend", "02")
        self.be = KeyValues()
        c2.body().addWidget(self.be)
        lay.addWidget(c2)

        c3 = Card("Backend contract", "03")
        self.contract = KeyValues()
        c3.body().addWidget(self.contract)
        c3.body().addWidget(Label("How each core.py function is called. “assumed” means the signature did "
                                  "not say; “unsupported” is never called.", "sub", wrap=True))
        self.copy = Button("Copy report", "quiet")
        row = QHBoxLayout()
        row.addWidget(self.copy)
        row.addStretch(1)
        c3.body().addLayout(row)
        lay.addWidget(c3)
        lay.addStretch(1)
        self.edge_cards = (c1, c2, c3)

        self.refresh.clicked.connect(backend.refresh)
        self.copy.clicked.connect(self._copy)
        for sig in (backend.connection, backend.battery, backend.eq_mode, backend.lights, backend.color,
                    backend.sidetone, backend.link, backend.firmware):
            sig.connect(self.refresh_rows)
        backend.report.connect(self._on_report)
        backend.result.connect(self._on_result)
        state.changed.connect(self._edges)
        self._edges()
        self.refresh_rows()

    def _edges(self):
        edge = self.state.ui()
        for c in self.edge_cards:
            c.set_edge(edge, 0.8)

    def _on_report(self, rep):
        self._report = rep
        rows = []
        for name, status, sig, call in rep.get("rows", []):
            detail = sig if sig else call
            rows.append((name, f"{_STATUS_SYMBOL[status]}  {detail}" if status != "ok" else detail,
                         _STATUS_KIND[status]))
        if rep.get("error"):
            rows.insert(0, ("error", rep["error"], "bad"))
        self.contract.set_rows(rows or [("core", "not loaded", "dim")])
        self.refresh_rows()

    def _on_result(self, op: str, ok: bool, message: str):
        if not ok:
            self._last_error = f"{op}: {message}"
            self.refresh_rows()

    def _copy(self):
        if self._report is None:
            self.notify("Nothing to copy yet", "warn")
            return
        QApplication.clipboard().setText(report_text(self._report))
        self.notify("Backend report copied", "ok")

    def refresh_rows(self, *_):
        s = self.backend.snap
        link = {"wireless": ("2.4 GHz", "ok"), "bluetooth": ("Bluetooth", "info")}.get(s["link"], ("—", "dim"))
        pct = s["pct"]
        batt = "—" if pct is None else f"{int(round(pct))}%" + ("  charging" if s["charging"] else "")
        self.live.set_rows([
            ("Model", "Barracuda X Chroma", "neutral"),
            ("Firmware", s["fw"] or "—", "neutral" if s["fw"] else "dim"),
            ("Link", link[0], link[1]),
            ("Battery", batt, "dim" if pct is None else "ok" if pct > 30 else "warn" if pct > 15 else "bad"),
            ("Lights", "—" if s["lights"] is None else "On" if s["lights"] else "Off",
             "dim" if s["lights"] is None else "ok" if s["lights"] else "neutral"),
            ("Profile", fx.EQ_LABELS.get(s["eq"], "—"), "neutral" if s["eq"] else "dim"),
            ("Sidetone", f"{'On' if s['side_on'] else 'Off'}  {s['side']}", "ok" if s["side_on"] else "neutral"),
            ("Colour", self.state.target().upper(), "accent"),
        ])
        rep = self._report or {}
        online = s["online"]
        self.be.set_rows([
            ("Status", s["detail"], "ok" if online else "dim" if online is None else "bad"),
            ("Source", rep.get("source", "—"), "neutral"),
            ("Persistence", rep.get("persistence", "—"), "neutral"),
            ("Sidetone range", rep.get("volume_range", "—"), "neutral"),
            ("Polling", "link 5 s, state 20 s", "dim"),
            ("Last error", self._last_error, "dim" if self._last_error == "none" else "warn"),
        ])
