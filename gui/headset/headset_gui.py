"""Razer Barracuda X Chroma — PyQt6 control GUI."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "headset"))

from headset import core, settings

from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QColorDialog, QFrame, QHBoxLayout, QLabel,
                             QMainWindow, QProgressBar, QPushButton, QSizePolicy, QSlider,
                             QVBoxLayout, QWidget)

SIDE_DAEMON = "razer-sidetone-daemon.service"

# Deeper surfaces + a per-button state glow. No emoji/icon font dependencies so it
# renders identically headless and on a stripped Cinnamon install.
STYLESHEET = """
QMainWindow {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0e1117, stop:1 #080a0e);
}
QWidget { color: #e8eaed; }

QLabel {
    color: #e8eaed;
    font-size: 13px;
    font-weight: 400;
    background: transparent;
}
QLabel#device {
    color: #f5f7fa;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 1px;
}
QLabel#section {
    color: #6b7280;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.5px;
}
QLabel#value {
    color: #e8eaed;
    font-size: 22px;
    font-weight: 600;
}
QLabel#value-accent {
    color: #00d4aa;
    font-size: 32px;
    font-weight: 700;
    letter-spacing: -0.5px;
}
QLabel#secondary {
    color: #8a94a3;
    font-size: 12px;
    font-weight: 500;
}
QLabel#status {
    color: #ef4444;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.5px;
}

QFrame#card {
    background-color: #14181f;
    border: 1px solid #232934;
    border-radius: 12px;
}
QFrame#card:hover {
    background-color: #161a22;
    border: 1px solid #2d3545;
}

QPushButton {
    background-color: #1a1f29;
    border: 1px solid #262d3a;
    border-radius: 8px;
    color: #b8c0cc;
    font-size: 12px;
    font-weight: 600;
    padding: 9px 14px;
    letter-spacing: 0.5px;
}
QPushButton:hover {
    background-color: #212836;
    border: 1px solid #333b4d;
    color: #e8eaed;
}
QPushButton:pressed {
    background-color: #151a22;
}
QPushButton:checked {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(0, 212, 170, 48), stop:1 rgba(0, 212, 170, 24));
    color: #00d4aa;
    border: 1px solid #00d4aa;
}
QPushButton:checked:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(0, 212, 170, 64), stop:1 rgba(0, 212, 170, 32));
}
QPushButton:disabled {
    background-color: #14171e;
    border: 1px solid #1e222b;
    color: #4a505c;
}

QSlider { background: transparent; }
QSlider::groove:horizontal {
    background-color: #232934;
    border: none;
    height: 6px;
    border-radius: 3px;
    margin: 9px 0;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00bf96, stop:1 #00d4aa);
    border: none;
    border-radius: 3px;
    height: 6px;
    margin: 9px 0;
}
QSlider::add-page:horizontal {
    background-color: #232934;
    border: none;
    border-radius: 3px;
    height: 6px;
    margin: 9px 0;
}
QSlider::handle:horizontal {
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border: 2px solid #0d0f14;
    border-radius: 8px;
    background-color: #e8eaed;
}
QSlider::handle:horizontal:hover {
    background-color: #00e8bb;
    border: 2px solid #00d4aa;
}
QSlider:disabled::handle:horizontal {
    background-color: #4a505c;
    border: 2px solid #232934;
}
QSlider:disabled::sub-page:horizontal { background: #232934; }
QSlider:disabled::add-page:horizontal { background: #1a1e28; }

QProgressBar#batteryBar {
    background-color: #1a1f29;
    border: none;
    border-radius: 3px;
    height: 8px;
    text-align: center;
}
QProgressBar#batteryBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00bf96, stop:1 #00d4aa);
    border-radius: 3px;
}

QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical {
    background-color: #2a3240;
    border-radius: 4px;
    min-height: 32px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0; background: none;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
"""


def card(title):
    frame = QFrame()
    frame.setObjectName("card")
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(22, 18, 22, 18)
    layout.setSpacing(12)
    label = QLabel(title.upper())
    label.setObjectName("section")
    font = label.font()
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
    label.setFont(font)
    layout.addWidget(label)
    return frame, layout


def service_active():
    result = subprocess.run(["systemctl", "--user", "is-active", SIDE_DAEMON],
                            capture_output=True, text=True)
    return result.stdout.strip() == "active"


def service_set(action):
    subprocess.run(["systemctl", "--user", action, SIDE_DAEMON],
                   capture_output=True, text=True)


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
        column.setContentsMargins(24, 20, 24, 20)
        column.setSpacing(16)

        # Header sits flush against the top margin — first card begins at y≈24
        # in central-widget coordinates, addressing HEADSET-002.
        header = QWidget()
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(10)

        self.connection_dot = QLabel("●")
        self.connection_dot.setStyleSheet("color: #4a505c; font-size: 11px;")
        self.connection_dot.setToolTip("Connection status")
        header_row.addWidget(self.connection_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        device_name = QLabel("RAZER BARRACUDA X CHROMA")
        device_name.setObjectName("device")
        header_row.addWidget(device_name, 0, Qt.AlignmentFlag.AlignVCenter)
        header_row.addStretch()

        self.firmware_label = QLabel("Firmware: —")
        self.firmware_label.setObjectName("section")
        header_row.addWidget(self.firmware_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.link_state = QLabel("")
        self.link_state.setObjectName("secondary")
        header_row.addWidget(self.link_state, 0, Qt.AlignmentFlag.AlignVCenter)

        column.addWidget(header)

        # --- Battery ---
        battery_card, layout = card("Battery")
        row = QHBoxLayout()
        row.setSpacing(14)
        self.battery_value = QLabel("—")
        self.battery_value.setObjectName("value-accent")
        self.battery_value.setToolTip("Battery level")
        row.addWidget(self.battery_value, 0, Qt.AlignmentFlag.AlignBottom)

        state_col = QVBoxLayout()
        state_col.setSpacing(2)
        state_col.addStretch()
        self.battery_state = QLabel("")
        self.battery_state.setObjectName("secondary")
        state_col.addWidget(self.battery_state)
        row.addLayout(state_col)
        row.addStretch()
        layout.addLayout(row)

        self.battery_bar = QProgressBar()
        self.battery_bar.setObjectName("batteryBar")
        self.battery_bar.setRange(0, 100)
        self.battery_bar.setValue(0)
        self.battery_bar.setTextVisible(False)
        self.battery_bar.setFixedHeight(8)
        layout.addWidget(self.battery_bar)

        # --- Equalizer ---
        eq_card, layout = card("Equalizer")
        self.eq_current = QLabel("Current: —")
        self.eq_current.setObjectName("secondary")
        layout.addWidget(self.eq_current)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.eq_buttons = QButtonGroup(self)
        self.eq_buttons.setExclusive(True)
        for mode in ("music", "custom", "game", "movie"):
            button = QPushButton(mode.upper())
            button.setCheckable(True)
            button.setMinimumHeight(38)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"Set EQ preset to {mode}")
            button.clicked.connect(lambda _=False, value=mode: self._set_eq(value))
            self.eq_buttons.addButton(button)
            row.addWidget(button)
        layout.addLayout(row)

        # --- Sidetone ---
        sidetone_card, layout = card("Sidetone")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.sidetone_modes = QButtonGroup(self)
        self.sidetone_modes.setExclusive(True)
        for mode in ("auto", "on", "off"):
            button = QPushButton(mode.upper())
            button.setCheckable(True)
            button.setMinimumHeight(34)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"Sidetone: {mode} (auto = mic-aware daemon)")
            button.clicked.connect(
                lambda _=False, value=mode: self._set_sidetone_mode(value))
            self.sidetone_modes.addButton(button)
            row.addWidget(button)
        layout.addLayout(row)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.sidetone_slider = QSlider(Qt.Orientation.Horizontal)
        self.sidetone_slider.setRange(0, 100)
        self.sidetone_slider.setSizePolicy(QSizePolicy.Policy.Expanding,
                                           QSizePolicy.Policy.Fixed)
        self.sidetone_slider.setFixedHeight(24)
        self.sidetone_slider.setToolTip("Sidetone volume")
        self.sidetone_value = QLabel("—")
        self.sidetone_value.setObjectName("secondary")
        self.sidetone_value.setMinimumWidth(48)
        self.sidetone_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.sidetone_slider, 1)
        row.addWidget(self.sidetone_value)
        layout.addLayout(row)
        self.sidetone_slider.valueChanged.connect(self._sidetone_moved)
        self.sidetone_slider.sliderReleased.connect(self._sidetone_commit)

        # --- Lighting ---
        lights_card, layout = card("Lighting")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.lights_button = QPushButton("LIGHTS")
        self.lights_button.setCheckable(True)
        self.lights_button.setMinimumHeight(38)
        self.lights_button.setSizePolicy(QSizePolicy.Policy.Expanding,
                                         QSizePolicy.Policy.Preferred)
        self.lights_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lights_button.setToolTip("Toggle headset RGB lighting")
        self.lights_button.clicked.connect(self._lights_toggled)
        row.addWidget(self.lights_button, 1)

        self.lights_state = QLabel("OFF")
        self.lights_state.setObjectName("secondary")
        row.addWidget(self.lights_state)

        self.color_swatch = QFrame()
        self.color_swatch.setFixedSize(24, 24)
        saved_color = self._settings.get("color_hex") or "#00d4aa"
        self.color_swatch.setStyleSheet(
            f"background-color: {saved_color}; border-radius: 6px; "
            "border: 1px solid #2d3545;")
        self.color_swatch.setToolTip("Current lighting color")
        row.addWidget(self.color_swatch)

        self.pick_color = QPushButton("PICK COLOR")
        self.pick_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pick_color.setToolTip("Choose RGB lighting color")
        self.pick_color.clicked.connect(self._pick_color)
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

        # Fixed size, but exact: the card stack fits without clipping.
        self.setFixedSize(640, 703)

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

    # --- plumbing ---------------------------------------------------------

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

    # --- battery / connection ---------------------------------------------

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
            level = int(data["level"])
            self.battery_value.setText(f"{level}%")
            self.battery_value.setObjectName("value-accent")
            self.battery_bar.setValue(level)
            self.battery_state.setText(
                "Charging" if data.get("charging") else "Discharging")
            self.connection_dot.setStyleSheet("color: #00d4aa; font-size: 11px;")
            self.connection_dot.setToolTip("Connected")
        else:
            self.battery_value.setText("—")
            self.battery_value.setObjectName("secondary")
            self.battery_bar.setValue(0)
            self.battery_state.setText("Disconnected")
            self.connection_dot.setStyleSheet("color: #ef4444; font-size: 11px;")
            self.connection_dot.setToolTip("Disconnected")

        self.battery_value.style().unpolish(self.battery_value)
        self.battery_value.style().polish(self.battery_value)
        for control in ((self.sidetone_slider, self.lights_button, self.pick_color)
                        + tuple(self.sidetone_modes.buttons())
                        + tuple(self.eq_buttons.buttons())):
            control.setEnabled(connected)

    # --- equalizer --------------------------------------------------------

    def _eq_reply(self, mode):
        self.eq_current.setText(f"Current: {mode}")
        for button in self.eq_buttons.buttons():
            button.setChecked(button.text().lower() == mode)

    def _set_eq(self, mode):
        def done(_):
            self.run(core.get_eq, self._eq_reply)
        self.run(lambda: core.set_eq(mode), done)

    # --- sidetone ---------------------------------------------------------

    def _service_reply(self, active):
        self._service_active = bool(active)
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
            saved = int(percent)
            self._settings["sidetone_volume"] = saved
            settings.save(sidetone_volume=saved)
        elif saved is not None and 0 <= percent <= 100 and percent != saved:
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

    # --- lighting ---------------------------------------------------------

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
        initial = QColor(self._settings.get("color_hex") or "#00d4aa")
        color = QColorDialog.getColor(initial, parent=self)
        if color.isValid():
            hex_str = color.name()
            self._settings["color_hex"] = hex_str
            settings.save(color_hex=hex_str)
            self.color_swatch.setStyleSheet(
                f"background-color: {hex_str}; border-radius: 6px; "
                "border: 1px solid #2d3545;")
            self.run(lambda: core.set_color(color.red(), color.green(), color.blue()))

    # --- misc replies -----------------------------------------------------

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