"""Confirmation overlay: scrim + panel, drawn inside the window (no stock
dialogs). Used before anything that overwrites state on the mouse."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import fx, theme
from .kit import Button, Card, Label, ScrollArea, Tween
from .theme import HAIR, INSET, qc


class _Well(QWidget):
    """Recessed monospace box holding the exact payload."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 4, 8)
        self.area = ScrollArea(self)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 10, 0)
        self.text = Label("", "mono")
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        il.addWidget(self.text)
        il.addStretch(1)
        self.area.setWidget(inner)
        lay.addWidget(self.area)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.setBrush(QColor(INSET))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), theme.RADIUS_CTRL, theme.RADIUS_CTRL)


class ConfirmModal(QWidget):
    """`ask(...)` fades in; `confirmed` fires only from the confirm button.
    Cancel has focus, so a stray Enter never writes."""

    confirmed = pyqtSignal()
    closed = pyqtSignal()

    W, H = 500, 430

    def __init__(self, host: QWidget):
        super().__init__(host)
        self._host = host
        self._fade = Tween(self, 0.0, 200, on_change=self._on_fade)
        self._panel = Card("", self, hero=True, pad=(22, 18, 22, 18))
        lay = self._panel.body()
        self.title = Label("", "heading")
        self.note = Label("", "sub", wrap=True)
        self.changes = Label("", "body", wrap=True)
        self.changes.setTextFormat(Qt.TextFormat.PlainText)
        self.caption = Label("Payload sent to the daemon", "micro")
        self.well = _Well()
        self.well.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        lay.addWidget(self.title)
        lay.addWidget(self.note)
        lay.addSpacing(2)
        lay.addWidget(self.changes)
        lay.addSpacing(2)
        lay.addWidget(self.caption)
        lay.addWidget(self.well, 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.cancel_btn = Button("Cancel", "quiet")
        self.ok_btn = Button("Confirm", "primary", "check")
        self.cancel_btn.clicked.connect(self.dismiss)
        self.ok_btn.clicked.connect(self._confirm)
        row.addWidget(self.cancel_btn)
        row.addWidget(self.ok_btn)
        lay.addLayout(row)
        self._open = False
        host.installEventFilter(self)
        self.hide()

    def is_open(self) -> bool:
        return self._open

    def ask(self, title: str, note: str, changes: str, payload: str, confirm_text: str):
        self.title.setText(title)
        self.note.setText(note)
        self.changes.setText(changes)
        self.well.text.setText(payload)
        self.well.setVisible(bool(payload))
        self.caption.setVisible(bool(payload))
        self.ok_btn.setText(confirm_text)
        self.ok_btn.updateGeometry()
        self._open = True
        self.setGeometry(self._host.rect())
        self.raise_()
        self.show()
        self._relayout()
        self.cancel_btn.setFocus()
        self._fade.to(1.0)

    def dismiss(self):
        if not self._open:
            return
        self._open = False
        self._fade.to(0.0, 160)
        QTimer.singleShot(180, self._finish)
        self.closed.emit()

    def _confirm(self):
        if not self._open:          # a second click during the fade-out
            return
        self.dismiss()
        self.confirmed.emit()

    def _finish(self):
        if not self._open:
            self.hide()

    def eventFilter(self, obj, ev):
        if obj is self._host and ev.type() == QEvent.Type.Resize and self.isVisible():
            self.setGeometry(self._host.rect())
            self._relayout()
        return False

    def _relayout(self):
        w = min(self.width() - 60, self.W)
        h = min(self.height() - 50, self.H)
        off = int((1.0 - fx.out_cubic(self._fade.value)) * 12)
        self._panel.setGeometry((self.width() - w) // 2, (self.height() - h) // 2 + off, w, h)

    def _on_fade(self):
        if self.isVisible():
            self._relayout()
        self.update()

    def focusNextPrevChild(self, nxt):
        # keep keyboard focus inside the dialog while it is up
        order = [self.cancel_btn, self.ok_btn]
        cur = self.focusWidget()
        i = order.index(cur) if cur in order else 0
        order[(i + (1 if nxt else -1)) % len(order)].setFocus(Qt.FocusReason.TabFocusReason)
        return True

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.dismiss()
        else:
            e.accept()

    def mousePressEvent(self, e):
        if not self._panel.geometry().contains(e.position().toPoint()):
            self.dismiss()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), qc("#030507", int(200 * self._fade.value)))
