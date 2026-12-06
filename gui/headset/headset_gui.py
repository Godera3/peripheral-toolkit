"""
Razer Barracuda X Chroma — PyQt6 control GUI (v1).

Contract extracted from headset/headset/core.py (imported as `from headset import core`,
the package context core.py requires via its own `from . import device, protocol`):

  EQ_MODES = {"game": 0x07, "music": 0x08, "movie": 0x09, "custom": 0xFF}

  Public functions (synchronous hidraw I/O):
    get_battery() -> int                              # percentage, -1 = disconnected
    get_battery_detailed() -> dict                    # {"level": int, "charging": bool, "connected": bool}
    get_eq() -> str                                   # key of EQ_MODES, or "unknown"
    set_eq(mode_str: str)                             # one of EQ_MODES keys
    get_lights_state() -> bool
    set_lights_on() / set_lights_off()
    set_sidetone(on: bool)
    get_sidetone_volume() -> int                      # percent 0-100, -1 = unknown
    set_sidetone_volume(percent: int)                 # percent 0-100, mapped to hardware 0-15 inside
    set_color(r: int, g: int, b: int)
    get_link_state() -> int                           # 1 = 2.4GHz dongle, 0 = Bluetooth
    get_firmware_version() -> str
    listen_events()                                   # blocking loop, not callable from a GUI
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "headset"))

from headset import core

from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton,
                             QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget)

STYLESHEET = """
QMainWindow { background-color: #0d0f14; }
QLabel { color: #e8eaed; font-size: 13px; font-weight: 400; background: transparent; }
QLabel#section { color: #5a5f6e; font-size: 11px; font-weight: 600; }
QLabel#device { color: #9aa4b2; font-size: 13px; font-weight: 600; }
QLabel#value { color: #e8eaed; font-size: 22px; font-weight: 600; }
QLabel#value-accent { color: #00d4aa; font-size: 22px; font-weight: 600; }
QLabel#secondary { color: #9aa4b2; }
QLabel#status { color: #ef4444; }
QFrame#card { background-color: #14171e; border: 1px solid #252a35; border-radius: 8px; }
QFrame#card:hover { background-color: #1a1e28; }
QPushButton { background-color: #14171e; border: 1px solid #252a35; border-radius: 6px; color: #e8eaed; font-size: 13px; font-weight: 500; padding: 8px 16px; }
QPushButton:hover { background-color: #1a1e28; }
QPushButton:pressed { background-color: #0d0f14; }
QPushButton:checked { color: #00d4aa; border-color: #00d4aa; }
QPushButton:disabled { color: #5a5f6e; border-color: #252a35; }
QSlider { background: transparent; }
QSlider::groove:horizontal { height: 4px; background-color: #252a35; border-radius: 2px; }
QSlider::sub-page:horizontal { background-color: #00d4aa; border-radius: 2px; }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background-color: #e8eaed; }
QSlider::handle:horizontal:hover { background-color: #00e8bb; }
QSlider:disabled::handle:horizontal { background-color: #5a5f6e; }
QSlider:disabled::sub-page:horizontal { background-color: #252a35; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background-color: #252a35; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background-color: #5a5f6e; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: none; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
"""


def card(title):
    frame = QFrame()
    frame.setObjectName("card")
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(16)
    label = QLabel(title.upper())
    label.setObjectName("section")
    font = label.font()
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
    label.setFont(font)
    layout.addWidget(label)
    return frame, layout


class Emitter(QObject):
    done = pyqtSignal(object, object)
    failed = pyqtSignal(object, str)


EMITTER = Emitter()


class Worker(QRunnable):
    def __init__(self, fn, on_done):
        super().__init__()
        self.fn, self.on_done = fn, on_done

    def run(self):
        try:
            result = self.fn()
        except Exception as exc:
            EMITTER.failed.emit(self.on_done, str(exc))
        else:
            EMITTER.done.emit(self.on_done, result)


class HeadsetWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Razer Barracuda X Chroma")
        self.setMinimumSize(640, 560)
        EMITTER.done.connect(self._on_done)
        EMITTER.failed.connect(self._on_fail)

        root = QWidget()
        self.setCentralWidget(root)
        column = QVBoxLayout(root)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(16)

        header = QWidget()
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(16)
        device_name = QLabel("RAZER BARRACUDA X CHROMA")
        device_name.setObjectName("device")
        device_font = device_name.font()
        device_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
        device_name.setFont(device_font)
        header_row.addWidget(device_name)
        header_row.addStretch()
        self.link_state = QLabel("")
        self.link_state.setObjectName("secondary")
        header_row.addWidget(self.link_state)
        column.addWidget(header)

        battery_card, layout = card("Battery")
        battery_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.battery_value = QLabel("—")
        self.battery_value.setObjectName("value-accent")
        self.battery_off = QLabel("Disconnected")
        self.battery_off.setObjectName("value")
        self.battery_off.setVisible(False)
        layout.addWidget(self.battery_value)
        layout.addWidget(self.battery_off)

        sidetone_card, layout = card("Sidetone")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.sidetone_slider = QSlider(Qt.Orientation.Horizontal)
        self.sidetone_slider.setRange(0, 100)
        self.sidetone_slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.sidetone_value = QLabel("—")
        self.sidetone_value.setObjectName("secondary")
        row.addWidget(self.sidetone_slider, 1)
        row.addWidget(self.sidetone_value)
        layout.addLayout(row)
        self.sidetone_slider.valueChanged.connect(self._sidetone_moved)
        self.sidetone_slider.sliderReleased.connect(self._sidetone_commit)

        lights_card, layout = card("Lights")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.lights_button = QPushButton("LIGHTS")
        self.lights_button.setCheckable(True)
        self.lights_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.lights_button.clicked.connect(self._lights_toggled)
        self.lights_state = QLabel("OFF")
        self.lights_state.setObjectName("secondary")
        row.addWidget(self.lights_button, 1)
        row.addWidget(self.lights_state)
        layout.addLayout(row)

        for card_frame in (battery_card, sidetone_card, lights_card):
            column.addWidget(card_frame)

        self.status = QLabel("")
        self.status.setObjectName("section")
        self.status.setWordWrap(True)
        column.addWidget(self.status)

        self._set_status()
        self.run(core.get_battery_detailed, self._battery_reply)
        self.run(core.get_sidetone_volume, self._sidetone_reply)
        self.run(core.get_lights_state, self._lights_reply)
        self.run(core.get_link_state, self._link_reply)

    def run(self, fn, on_done=None):
        QThreadPool.globalInstance().start(Worker(fn, on_done))

    def _on_done(self, on_done, result):
        if on_done:
            on_done(result)

    def _on_fail(self, on_done, message):
        self._error(message)

    def _set_status(self, message=""):
        self.status.setText(message or "RAZER HID PROTOCOL")
        self.status.setObjectName("status" if message else "section")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _error(self, message):
        self._set_status(message)

    def _battery_reply(self, data):
        connected = bool(data.get("connected")) and data.get("level", -1) >= 0
        self.battery_value.setVisible(connected)
        self.battery_off.setVisible(not connected)
        if connected:
            bolt = " ⚡" if data.get("charging") else ""
            self.battery_value.setText(f"{data['level']}%{bolt}")
        self.sidetone_slider.setEnabled(connected)
        self.lights_button.setEnabled(connected)

    def _sidetone_reply(self, percent):
        self.sidetone_slider.blockSignals(True)
        if 0 <= percent <= 100:
            self.sidetone_slider.setValue(int(percent))
            self.sidetone_value.setText(f"{int(percent)}%")
            self.sidetone_value.setObjectName("value-accent")
        else:
            self.sidetone_value.setText("—")
            self.sidetone_value.setObjectName("secondary")
        self.sidetone_slider.blockSignals(False)
        self.sidetone_value.style().unpolish(self.sidetone_value)
        self.sidetone_value.style().polish(self.sidetone_value)

    def _sidetone_moved(self, value):
        self.sidetone_value.setText(f"{value}%")
        self.sidetone_value.setObjectName("value-accent")
        self.sidetone_value.style().unpolish(self.sidetone_value)
        self.sidetone_value.style().polish(self.sidetone_value)
        if not self.sidetone_slider.isSliderDown():
            self._sidetone_commit()

    def _sidetone_commit(self):
        value = int(self.sidetone_slider.value())
        self.run(lambda: core.set_sidetone_volume(value))

    def _lights_reply(self, on):
        self.lights_button.blockSignals(True)
        self.lights_button.setChecked(bool(on))
        self.lights_button.blockSignals(False)
        self.lights_state.setText("ON" if on else "OFF")
        self.lights_state.setObjectName("value-accent" if on else "secondary")
        self.lights_state.style().unpolish(self.lights_state)
        self.lights_state.style().polish(self.lights_state)

    def _lights_toggled(self, on):
        self.lights_state.setText("ON" if on else "OFF")
        self.lights_state.setObjectName("value-accent" if on else "secondary")
        self.lights_state.style().unpolish(self.lights_state)
        self.lights_state.style().polish(self.lights_state)
        self.run(lambda: core.set_lights_on() if on else core.set_lights_off())

    def _link_reply(self, state):
        self.link_state.setText("2.4 GHz" if state else "Bluetooth")


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = HeadsetWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
