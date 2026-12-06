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

  TODO: missing sidetone on/off getter in core.py — mode is derived from the daemon state

Sibling module headset/headset/settings.py (same package):
    raw() -> dict     # whatever is on disk, without defaults
    load() -> dict    # stored settings merged over the defaults
    save(**changes)   # merge and write back to ~/.config/barracuda-gui.json
    Keys: sidetone_volume (0-100, absent until the user picks one),
          sidetone_mode ("auto"/"on"/"off"), lights_on, color_hex, eq_mode
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "headset"))

from headset import core, settings

from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QColorDialog, QFrame, QHBoxLayout, QLabel,
                             QMainWindow, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget)

SIDE_DAEMON = "razer-sidetone-daemon.service"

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
QSlider::groove:horizontal { 
    background: transparent; 
    background-color: transparent; 
    background-image: none; 
    border: none; 
    height: 4px; 
    margin: 8px 0; 
}
QSlider::sub-page:horizontal { 
    background-color: #00d4aa; 
    border: none; 
    border-radius: 2px; 
    height: 4px; 
    margin: 8px 0; 
}
QSlider::add-page:horizontal { 
    background-color: #252a35; 
    border: none; 
    border-radius: 2px; 
    height: 4px; 
    margin: 8px 0; 
}
QSlider::handle:horizontal { 
    width: 14px; 
    height: 14px; 
    margin: -5px 0; 
    border: none; 
    border-radius: 7px; 
    background-color: #e8eaed; 
}
QSlider::handle:horizontal:hover { 
    background-color: #00e8bb; 
}
QSlider:disabled::handle:horizontal { 
    background-color: #5a5f6e; 
}
QSlider:disabled::sub-page:horizontal { 
    background-color: #252a35; 
}
QSlider:disabled::add-page:horizontal { 
    background-color: #252a35; 
}
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background-color: #252a35; border-radius: 4px; min-height: 32px; }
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


def service_active():
    result = subprocess.run(["systemctl", "--user", "is-active", SIDE_DAEMON],
                            capture_output=True, text=True)
    return result.stdout.strip() == "active"


def service_set(action):
    subprocess.run(["systemctl", "--user", action, SIDE_DAEMON], capture_output=True, text=True)


class Emitter(QObject):
    done = pyqtSignal(object, object)
    failed = pyqtSignal(object, str)


EMITTER = Emitter()

POOL = QThreadPool()
POOL.setMaxThreadCount(1)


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
        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "razer.webp")))
        self.setMinimumSize(640, 560)
        self._settings = settings.load()
        self._service_active = False
        EMITTER.done.connect(self._on_done)
        EMITTER.failed.connect(self._on_fail)

        root = QWidget()
        self.setCentralWidget(root)
        column = QVBoxLayout(root)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(28)

        header = QWidget()
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(16)
        device_name = QLabel("RAZER BARRACUDA X CHROMA")
        device_name.setObjectName("device")
        device_font = device_name.font()
        device_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
        device_name.setFont(device_font)
        identity = QVBoxLayout()
        identity.setSpacing(8)
        identity.addWidget(device_name)
        self.firmware_label = QLabel("Firmware: —")
        self.firmware_label.setObjectName("section")
        identity.addWidget(self.firmware_label)
        header_row.addLayout(identity)
        header_row.addStretch()
        self.link_state = QLabel("")
        self.link_state.setObjectName("secondary")
        header_row.addWidget(self.link_state)
        column.addWidget(header)

        battery_card, layout = card("Battery")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.battery_value = QLabel("—")
        self.battery_value.setObjectName("value-accent")
        self.battery_state = QLabel("")
        self.battery_state.setObjectName("secondary")
        row.addWidget(self.battery_value)
        row.addStretch()
        row.addWidget(self.battery_state)
        layout.addLayout(row)

        eq_card, layout = card("Equalizer")
        self.eq_current = QLabel("Current: —")
        self.eq_current.setObjectName("secondary")
        layout.addWidget(self.eq_current)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.eq_buttons = QButtonGroup(self)
        self.eq_buttons.setExclusive(True)
        for mode in ("music", "custom", "game", "movie"):
            button = QPushButton(mode.upper())
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.clicked.connect(lambda _=False, value=mode: self._set_eq(value))
            self.eq_buttons.addButton(button)
            row.addWidget(button)
        layout.addLayout(row)

        sidetone_card, layout = card("Sidetone")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.sidetone_modes = QButtonGroup(self)
        self.sidetone_modes.setExclusive(True)
        for mode in ("auto", "on", "off"):
            button = QPushButton(mode.upper())
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.clicked.connect(lambda _=False, value=mode: self._set_sidetone_mode(value))
            self.sidetone_modes.addButton(button)
            row.addWidget(button)
        layout.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.sidetone_slider = QSlider(Qt.Orientation.Horizontal)
        self.sidetone_slider.setRange(0, 100)
        # Fixed vertically: a Preferred policy lets the slider grow to the
        # height of the card and the groove then paints as a slab.
        self.sidetone_slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.sidetone_slider.setFixedHeight(20)
        self.sidetone_value = QLabel("—")
        self.sidetone_value.setObjectName("secondary")
        self.sidetone_value.setMinimumHeight(26)
        row.addWidget(self.sidetone_slider, 1)
        row.addWidget(self.sidetone_value)
        layout.addLayout(row)
        self.sidetone_slider.valueChanged.connect(self._sidetone_moved)
        self.sidetone_slider.sliderReleased.connect(self._sidetone_commit)

        lights_card, layout = card("Lighting")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.lights_button = QPushButton("LIGHTS")
        self.lights_button.setCheckable(True)
        self.lights_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.lights_button.clicked.connect(self._lights_toggled)
        self.lights_state = QLabel("OFF")
        self.lights_state.setObjectName("secondary")
        self.pick_color = QPushButton("PICK COLOR")
        self.pick_color.clicked.connect(self._pick_color)
        row.addWidget(self.lights_button, 1)
        row.addWidget(self.lights_state)
        row.addWidget(self.pick_color)
        layout.addLayout(row)

        for card_frame in (battery_card, eq_card, sidetone_card, lights_card):
            column.addWidget(card_frame)
        column.addStretch()

        self.status = QLabel("")
        self.status.setObjectName("section")
        self.status.setWordWrap(True)
        column.addWidget(self.status)

        self._set_status()
        self._battery_retries = 0
        root.layout().activate()
        hint = root.sizeHint()
        self.setFixedSize(max(640, hint.width()), max(560, hint.height()))

        battery_timer = QTimer(self)
        battery_timer.timeout.connect(self._refresh_battery)
        battery_timer.start(15000)
        eq_timer = QTimer(self)
        eq_timer.timeout.connect(lambda: self.run(core.get_eq, self._eq_reply))
        eq_timer.start(2000)
        self.run(core.get_battery_detailed, self._battery_reply)
        self.run(core.get_eq, self._eq_reply)
        self.run(core.get_sidetone_volume, self._sidetone_reply)
        self.run(core.get_lights_state, self._lights_reply)
        self.run(core.get_link_state, self._link_reply)
        self.run(core.get_firmware_version, self._firmware_reply)
        self.run(service_active, self._service_reply)

    def run(self, fn, on_done=None):
        POOL.start(Worker(fn, on_done))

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

    def _style_value(self, label, accent):
        label.setObjectName("value-accent" if accent else "secondary")
        label.style().unpolish(label)
        label.style().polish(label)

    def _refresh_battery(self):
        self.run(core.get_battery_detailed, self._battery_reply)

    def _battery_reply(self, data):
        connected = bool(data.get("connected")) and data.get("level", -1) >= 0
        if not connected and self._battery_retries < 2:
            self._battery_retries += 1
            QTimer.singleShot(500, self._refresh_battery)
            return
        self._battery_retries = 0
        if connected:
            self.battery_value.setText(f"{data['level']}%")
            self.battery_value.setObjectName("value-accent")
            self.battery_state.setText("Charging" if data.get("charging") else "Discharging")
        else:
            self.battery_value.setText("—")
            self.battery_value.setObjectName("secondary")
            self.battery_state.setText("Disconnected")
        self.battery_value.style().unpolish(self.battery_value)
        self.battery_value.style().polish(self.battery_value)
        for control in (self.sidetone_slider, self.lights_button, self.pick_color) + tuple(self.sidetone_modes.buttons()) + tuple(self.eq_buttons.buttons()):
            control.setEnabled(connected)

    def _eq_reply(self, mode):
        self.eq_current.setText(f"Current: {mode}")
        for button in self.eq_buttons.buttons():
            button.setChecked(button.text().lower() == mode)

    def _set_eq(self, mode):
        def done(_):
            self.run(core.get_eq, self._eq_reply)
        self.run(lambda: core.set_eq(mode), done)

    def _service_reply(self, active):
        self._service_active = bool(active)
        # If daemon is running, mode must be "auto" (daemon only runs in auto).
        # If daemon stopped, use stored mode (could be auto/on/off).
        mode = "auto" if active else self._settings.get("sidetone_mode", "off")
        self.sidetone_modes.blockSignals(True)
        for button in self.sidetone_modes.buttons():
            button.setChecked(button.text().lower() == mode)
        self.sidetone_modes.blockSignals(False)
        self._status_mode(mode)

    def _status_mode(self, mode):
        if mode == "auto":
            text = ("SIDETONE AUTO · MIC-AWARE" if self._service_active
                    else "SIDETONE AUTO · DAEMON STOPPED")
        else:
            text = f"SIDETONE {mode.upper()}"
        self.status.setText(text)

    def _set_sidetone_mode(self, mode):
        def write():
            # Save first: the daemon reads the stored mode when it starts.
            settings.save(sidetone_mode=mode)
            self._settings["sidetone_mode"] = mode
            if mode == "auto":
                service_set("start")
                self._service_active = True
            else:
                service_set("stop")
                self._service_active = False
                core.set_sidetone(mode == "on")
        def done(_):
            self._status_mode(mode)
        self.run(write, done)

    def _sidetone_reply(self, percent):
        saved = self._settings.get("sidetone_volume")
        if saved is None and 0 <= percent <= 100:
            # Nothing stored yet — keep whatever the headset reports.
            saved = int(percent)
            self._settings["sidetone_volume"] = saved
            settings.save(sidetone_volume=saved)
        elif saved is not None and 0 <= percent <= 100 and percent != saved:
            # The headset does not keep this value across a power cycle, so
            # put the stored choice back before showing it.
            self.run(lambda: core.set_sidetone_volume(saved))
            percent = saved
        self.sidetone_slider.blockSignals(True)
        if 0 <= percent <= 100:
            self.sidetone_slider.setValue(int(percent))
            self.sidetone_value.setText(f"{int(percent)}%")
            self._style_value(self.sidetone_value, True)
        else:
            self.sidetone_value.setText("—")
            self._style_value(self.sidetone_value, False)
        self.sidetone_slider.blockSignals(False)

    def _sidetone_moved(self, value):
        self.sidetone_value.setText(f"{value}%")
        self._style_value(self.sidetone_value, True)
        if not self.sidetone_slider.isSliderDown():
            self._sidetone_commit()

    def _sidetone_commit(self):
        value = int(self.sidetone_slider.value())
        self._settings["sidetone_volume"] = value
        settings.save(sidetone_volume=value)
        self.run(lambda: core.set_sidetone_volume(value))

    def _lights_reply(self, on):
        self.lights_button.blockSignals(True)
        self.lights_button.setChecked(bool(on))
        self.lights_button.blockSignals(False)
        self.lights_state.setText("ON" if on else "OFF")
        self._style_value(self.lights_state, on)

    def _lights_toggled(self, on):
        self.lights_state.setText("ON" if on else "OFF")
        self._style_value(self.lights_state, on)
        self.run(lambda: core.set_lights_on() if on else core.set_lights_off())

    def _pick_color(self):
        color = QColorDialog.getColor(parent=self)
        if color.isValid():
            self.run(lambda: core.set_color(color.red(), color.green(), color.blue()))

    def _link_reply(self, state):
        self.link_state.setText("2.4 GHz" if state else "Bluetooth")

    def _firmware_reply(self, version):
        self.firmware_label.setText(f"Firmware: {version}")


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = HeadsetWindow()

    def shutdown():
        EMITTER.done.disconnect()
        EMITTER.failed.disconnect()
        POOL.clear()
        POOL.waitForDone(3000)

    app.aboutToQuit.connect(shutdown)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
