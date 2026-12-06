"""
Logitech G Pro X Superlight 2 SE — PyQt6 control GUI (v1).

Contract extracted from mouse/daemon/hidpp_daemon.py (session bus):

  DBUS_NAME      = "com.logitech.HIDppDaemon"
  DBUS_PATH      = "/com/logitech/HIDppDaemon"
  DBUS_INTERFACE = "com.logitech.HIDppDaemon"

  @dbus.service.method:
    GetBattery()                          -> a{sv}  {level, charging, connected}
    GetDPI()                              -> a{sv}  {sensor, dpi_x, dpi_y, default_x, default_y, lod}
    GetDPIPresets()                       -> ai
    SetDPI(dpi: int, lod: int)            -> b
    SetDPIPersistent(dpi: int, lod: int)  -> b
    GetMode()                             -> s      ("onboard" | "host" | "unknown")
    SetMode(mode: str)                    -> b
    GetProfiles()                         -> a{sv}  {active, mode}
    SetActiveProfile(profile: int)        -> b
    GetButtons()                          -> a{sv}  {count, map}
    SetButtonMap(button_map: list)        -> b
    GetDeviceInfo()                       -> a{sv}  {name, model_id, fw_version}

  @dbus.service.signal:
    BatteryChanged(a{sv}), DPIChanged(a{sv}), ModeChanged(s)
"""
import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QScrollArea,
                             QSizePolicy, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

DBUS_NAME = "com.logitech.HIDppDaemon"
DBUS_PATH = "/com/logitech/HIDppDaemon"
DBUS_INTERFACE = "com.logitech.HIDppDaemon"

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
QPushButton#accent { background-color: #00d4aa; border-color: #00d4aa; color: #0d0f14; }
QPushButton#accent:hover { background-color: #00e8bb; border-color: #00e8bb; }
QPushButton#accent:pressed { background-color: #00bf96; border-color: #00bf96; }
QCheckBox { color: #9aa4b2; font-size: 13px; spacing: 8px; }
QCheckBox:hover { color: #e8eaed; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #252a35; border-radius: 4px; background-color: #14171e; }
QCheckBox::indicator:hover { background-color: #1a1e28; }
QCheckBox::indicator:checked { background-color: #00d4aa; border-color: #00d4aa; }
QSpinBox, QComboBox { background-color: #14171e; border: 1px solid #252a35; border-radius: 6px; color: #e8eaed; font-size: 13px; padding: 8px 16px; }
QSpinBox:hover, QComboBox:hover { background-color: #1a1e28; }
QSpinBox:disabled, QComboBox:disabled { color: #5a5f6e; }
QComboBox QAbstractItemView { background-color: #14171e; border: 1px solid #252a35; color: #e8eaed; selection-background-color: #1a1e28; selection-color: #00d4aa; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background-color: #252a35; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background-color: #5a5f6e; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: none; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: transparent; color: #9aa4b2; font-size: 13px; font-weight: 500; padding: 8px 16px; margin-right: 8px; border-bottom: 2px solid transparent; }
QTabBar::tab:hover { color: #e8eaed; }
QTabBar::tab:selected { color: #00d4aa; border-bottom: 2px solid #00d4aa; }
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


class MouseWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Logitech G Pro X Superlight 2 SE")
        self.setMinimumSize(640, 560)
        self._lod = 2
        self._dpi_x = 0
        self._error_text = ""

        self.iface = QDBusInterface(DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, QDBusConnection.sessionBus(), self)
        if not self.iface.isValid():
            QMessageBox.critical(
                None, "Logitech HID++ Control",
                "D-Bus interface not available.\n\nIs the hidpp-daemon service running?",
            )
            sys.exit(1)

        root = QWidget()
        self.setCentralWidget(root)
        column = QVBoxLayout(root)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(16)

        header = QWidget()
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(16)
        device_name = QLabel("LOGITECH G PRO X SUPERLIGHT 2 SE")
        device_name.setObjectName("device")
        device_font = device_name.font()
        device_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
        device_name.setFont(device_font)
        header_row.addWidget(device_name)
        header_row.addStretch()
        self.header_battery = QLabel("—")
        self.header_battery.setObjectName("value-accent")
        self.header_state = QLabel("")
        self.header_state.setObjectName("secondary")
        header_row.addWidget(self.header_battery)
        header_row.addWidget(self.header_state)
        column.addWidget(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._dpi_tab(), "DPI")
        self.tabs.addTab(self._buttons_tab(), "Buttons")
        self.tabs.addTab(self._advanced_tab(), "Advanced")
        column.addWidget(self.tabs, 1)

        self.status = QLabel("")
        self.status.setObjectName("section")
        self.status.setWordWrap(True)
        column.addWidget(self.status)

        self._set_status()
        self._refresh_dpi()
        self._refresh_presets()
        self._refresh_buttons()
        self._refresh_profiles()
        self._refresh_device()
        self._refresh_mode()
        self._refresh_battery()
        battery_timer = QTimer(self)
        battery_timer.timeout.connect(self._refresh_battery)
        battery_timer.start(10000)

    def _page(self, *cards):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(24)
        fills = False
        for card_frame in cards:
            layout.addWidget(card_frame)
            fills = fills or card_frame.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Expanding
        if not fills:
            layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        return scroll

    def _call(self, method, on_done, *args):
        watcher = QDBusPendingCallWatcher(self.iface.asyncCall(method, *args), self)
        watcher.finished.connect(lambda w, cb=on_done: self._call_done(w, cb))

    def _call_done(self, watcher, on_done):
        message = QDBusPendingReply(watcher).reply()
        watcher.deleteLater()
        if message.type() == QDBusMessage.MessageType.ErrorMessage:
            self._error(message.errorMessage())
            return
        self._error_text = ""
        self._set_status()
        if on_done:
            on_done(message.arguments())

    def _vars(self, arguments):
        data = arguments[0]
        return {key: (value.value() if hasattr(value, "value") else value) for key, value in data.items()}

    def _set_status(self, message=""):
        self.status.setText(message or "HID++ 2.0 · D-BUS")
        self.status.setObjectName("status" if message else "section")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _error(self, message):
        self._error_text = f"{self._error_text}\n{message}".strip()
        self._set_status(self._error_text)

    def _dpi_tab(self):
        dpi_card, layout = card("Current DPI")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.dpi_value = QLabel("—")
        self.dpi_value.setObjectName("value-accent")
        row.addWidget(self.dpi_value)
        row.addStretch()
        refresh = QPushButton("⟳")
        refresh.setToolTip("Refresh")
        refresh.clicked.connect(self._refresh_dpi)
        row.addWidget(refresh)
        layout.addLayout(row)

        presets_card, layout = card("Presets")
        self.preset_row = QHBoxLayout()
        self.preset_row.setSpacing(16)
        layout.addLayout(self.preset_row)
        self.presets = QButtonGroup(self)
        self.presets.setExclusive(True)

        custom_card, layout = card("Custom")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.custom_dpi = QSpinBox()
        self.custom_dpi.setRange(100, 25600)
        self.custom_dpi.setSingleStep(50)
        self.custom_dpi.setValue(1600)
        self.custom_dpi.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.lod_combo = QComboBox()
        for lod in (1, 2, 3):
            self.lod_combo.addItem(f"LOD {lod}", lod)
        apply_button = QPushButton("Apply")
        apply_button.setObjectName("accent")
        apply_button.clicked.connect(self._apply_custom)
        row.addWidget(self.custom_dpi, 1)
        row.addWidget(self.lod_combo)
        row.addWidget(apply_button)
        layout.addLayout(row)
        self.persist_check = QCheckBox("Persist DPI in host mode")
        layout.addWidget(self.persist_check)

        return self._page(dpi_card, presets_card, custom_card)

    def _refresh_dpi(self):
        self._call("GetDPI", self._dpi_reply)

    def _dpi_reply(self, arguments):
        data = self._vars(arguments)
        self._dpi_x = data.get("dpi_x", 0)
        self._lod = data.get("lod") or 2
        self.dpi_value.setText(f"X {data.get('dpi_x', 0)} · Y {data.get('dpi_y', 0)} · LOD {data.get('lod', 0)}")
        self.lod_combo.blockSignals(True)
        self.lod_combo.setCurrentIndex(max(0, self.lod_combo.findData(self._lod)))
        self.lod_combo.blockSignals(False)
        self._highlight_preset()

    def _refresh_presets(self):
        self._call("GetDPIPresets", self._presets_reply)

    def _presets_reply(self, arguments):
        values = [int(value) for value in arguments[0]] if arguments else []
        if not values:
            values = [400, 800, 1600, 3200]
        while self.preset_row.count():
            item = self.preset_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for value in values:
            button = QPushButton(str(value))
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.clicked.connect(lambda _=False, dpi=value: self._write_dpi(dpi))
            self.presets.addButton(button, value)
            self.preset_row.addWidget(button)
        self._highlight_preset()

    def _highlight_preset(self):
        for button in self.presets.buttons():
            button.setChecked(self.presets.id(button) == self._dpi_x)

    def _write_dpi(self, dpi):
        method = "SetDPIPersistent" if self.persist_check.isChecked() else "SetDPI"
        lod = int(self.lod_combo.currentData() or self._lod)

        def done(arguments):
            if not arguments or not arguments[0]:
                self._error(f"Device rejected {method}({dpi}, {lod})")
                return
            self._refresh_dpi()
        self._call(method, done, int(dpi), lod)

    def _apply_custom(self):
        self._write_dpi(self.custom_dpi.value())

    def _buttons_tab(self):
        buttons_card, layout = card("Button Map")
        buttons_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.button_grid = QGridLayout()
        self.button_grid.setHorizontalSpacing(24)
        self.button_grid.setVerticalSpacing(16)
        self.button_grid.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.button_grid)
        self.button_targets = []
        apply_button = QPushButton("Apply button map")
        apply_button.setObjectName("accent")
        apply_button.clicked.connect(self._apply_buttons)
        layout.addWidget(apply_button)
        return self._page(buttons_card)

    def _refresh_buttons(self):
        self._call("GetButtons", self._buttons_reply)

    def _buttons_reply(self, arguments):
        data = self._vars(arguments)
        count = int(data.get("count") or 0)
        mapping = data.get("map") or []
        while self.button_grid.count():
            item = self.button_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.button_targets = []
        for index in range(max(count, len(mapping))):
            name = QLabel(f"Button {index + 1}")
            name.setObjectName("secondary")
            target = QSpinBox()
            target.setRange(1, 5)
            target.setValue(int(mapping[index]) if index < len(mapping) else 1)
            target.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            self.button_grid.addWidget(name, index, 0)
            self.button_grid.addWidget(target, index, 1)
            self.button_targets.append(target)
        self.button_grid.setColumnStretch(0, 1)

    def _apply_buttons(self):
        values = [spin.value() for spin in self.button_targets]
        self._call("SetButtonMap", lambda args: self._refresh_buttons(), values)

    def _advanced_tab(self):
        mode_card, layout = card("Mode")
        mode_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Onboard (stored on mouse)", "onboard")
        self.mode_combo.addItem("Host (controlled by PC)", "host")
        self.mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.mode_combo.currentIndexChanged.connect(self._mode_selected)
        layout.addWidget(self.mode_combo)

        profiles_card, layout = card("Profile")
        self.profile_combo = QComboBox()
        for index in range(1, 6):
            self.profile_combo.addItem(f"Profile {index}", index - 1)
        self.profile_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.profile_combo.currentIndexChanged.connect(self._profile_selected)
        layout.addWidget(self.profile_combo)

        device_card, layout = card("Device")
        self.device_info = QLabel("—")
        self.device_info.setObjectName("secondary")
        layout.addWidget(self.device_info)

        about_card, layout = card("About")
        about = QLabel("Logitech HID++ Control v1 · PyQt6 · D-Bus")
        about.setObjectName("secondary")
        layout.addWidget(about)

        return self._page(mode_card, profiles_card, device_card, about_card)

    def _refresh_mode(self):
        self._call("GetMode", self._mode_reply)

    def _mode_reply(self, arguments):
        index = self.mode_combo.findData(arguments[0] if arguments else "unknown")
        self.mode_combo.blockSignals(True)
        self.mode_combo.setCurrentIndex(index)
        self.mode_combo.blockSignals(False)

    def _mode_selected(self, index):
        if index < 0:
            return
        mode = self.mode_combo.itemData(index)

        def done(arguments):
            if not arguments or not arguments[0]:
                self._error(f"Device rejected SetMode({mode})")
                return
            self._refresh_mode()
        self._call("SetMode", done, mode)

    def _refresh_profiles(self):
        self._call("GetProfiles", self._profiles_reply)

    def _profiles_reply(self, arguments):
        data = self._vars(arguments)
        index = self.profile_combo.findData(int(data.get("active") or 0))
        self.profile_combo.blockSignals(True)
        self.profile_combo.setCurrentIndex(max(0, index))
        self.profile_combo.blockSignals(False)

    def _profile_selected(self, index):
        if index < 0:
            return
        profile = self.profile_combo.itemData(index)

        def done(arguments):
            if not arguments or not arguments[0]:
                self._error(f"Device rejected SetActiveProfile({profile})")
                return
            self._refresh_profiles()
        self._call("SetActiveProfile", done, profile)

    def _refresh_device(self):
        self._call("GetDeviceInfo", self._device_reply)

    def _device_reply(self, arguments):
        data = self._vars(arguments)
        self.device_info.setText(f"Model {data.get('model_id', 0)} · Firmware {data.get('fw_version', 'unknown')}")

    def _refresh_battery(self):
        self._call("GetBattery", self._battery_reply)

    def _battery_reply(self, arguments):
        data = self._vars(arguments)
        level = data.get("level", -1)
        connected = bool(data.get("connected")) and 0 <= level <= 100
        if connected:
            self.header_battery.setText(f"{level}%")
            self.header_battery.setObjectName("value-accent")
            self.header_state.setText("⚡ Charging" if data.get("charging") else "Discharging")
        else:
            self.header_battery.setText("—")
            self.header_battery.setObjectName("secondary")
            self.header_state.setText("Disconnected")
        self.header_battery.style().unpolish(self.header_battery)
        self.header_battery.style().polish(self.header_battery)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = MouseWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
