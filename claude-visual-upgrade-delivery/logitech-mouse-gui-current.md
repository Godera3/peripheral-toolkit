# Logitech G Pro X Superlight 2 SE Mouse GUI — Current State for Claude Visual Upgrade

## 1. Device Identity

| Property | Value |
|----------|-------|
| Device | Logitech G Pro X Superlight 2 SE |
| USB ID | `046d:c547` (receiver), `046d:40a9` (mouse) |
| Protocol | Logitech HID++ 2.0 over `/dev/hidraw*` |
| Transport backend | `mouse/daemon/hidpp_daemon.py` — owns the hidraw node, exposes D-Bus |
| D-Bus name | `com.logitech.HIDppDaemon` |
| D-Bus object path | `/com/logitech/HIDppDaemon` |
| D-Bus interface | `com.logitech.HIDppDaemon` |

## 2. Backend Contract (D-Bus API the GUI consumes)

| Method | Signature | Returns | Purpose |
|--------|-----------|---------|---------|
| `GetBattery` | `() -> a{sv}` | `{level, charging, connected}` | Battery level %, charging bool, connected bool |
| `GetDPI` | `() -> a{sv}` | `{sensor, dpi_x, dpi_y, default_x, default_y, lod}` | Current sensor DPI X/Y, lift-off distance |
| `GetDPIPresets` | `() -> ai` | list of ints | Factory DPI preset steps (e.g. [400, 800, 1600, 3200, 6400]) |
| `SetDPI` | `(dpi: int, lod: int) -> b` | bool | Set DPI (volatile, host mode only) |
| `SetDPIPersistent` | `(dpi: int, lod: int) -> b` | bool | Set DPI and keep host mode for persistence |
| `GetMode` | `() -> s` | `"onboard" \| "host" \| "unknown"` | Control mode |
| `SetMode` | `(mode: str) -> b` | bool | Switch onboard/host mode |
| `GetProfiles` | `() -> a{sv}` | `{active, mode}` | Active profile index (0-4), mode |
| `SetActiveProfile` | `(profile: int) -> b` | bool | Switch active onboard profile |
| `GetButtons` | `() -> a{sv}` | `{count, map}` | Button count and remap map |
| `SetButtonMap` | `(button_map: list) -> b` | bool | Write button remap |
| `GetDeviceInfo` | `() -> a{sv}` | `{name, model_id, fw_version}` | Device identity |

Signals: `BatteryChanged(a{sv})`, `DPIChanged(a{sv})`, `ModeChanged(s)`

## 3. Current Visual Design (what exists right now)

### Technology stack
- **Framework:** PyQt6
- **Window type:** QMainWindow, fixed size (not resizable)
- **Window size:** ~640 × 620 px (setFixedSize from content sizeHint)
- **Styling:** Single inline `STYLESHEET` string applied via `app.setStyleSheet()`
- **Icons:** `gui/mouse/logitech.png` (window icon)
- **No theme module, no widget module, no external QSS file.** Everything is inline.

### Color palette (from STYLESHEET)
| Role | Hex | Usage |
|------|-----|-------|
| Window background | `#0d0f14` | QMainWindow background |
| Card background | `#14171e` | QFrame#card panels |
| Card hover | `#1a1e28` | QFrame#card:hover |
| Border | `#252a35` | Card/button/combo/spinbox borders |
| Border focus | `#3a4050` | Focused input borders |
| Accent (primary) | `#00d4aa` | Teal accent — accent buttons, checked state, slider fill, accent text |
| Accent hover | `#00e8bb` | Accent button hover |
| Accent pressed | `#00bf96` | Accent button pressed |
| Text primary | `#e8eaed` | Main labels, button text |
| Text secondary | `#9aa4b2` | Subtle labels, state text |
| Text muted | `#5a5f6e` | Section headers, disabled text |
| Text status | `#ef4444` | Error/status messages |

### Typography
| Role | Size | Weight | Usage |
|------|------|--------|-------|
| Body | 13px | 400 | Regular labels |
| Section | 11px | 600 | Card section titles, letter-spaced 0.5 |
| Value | 22px | 600 | Big value reads (DPI, battery %) |
| Device | 13px | 600 | Device name in header |

### Layout structure
- **Root:** QVBoxLayout, margins 24/24/24/24, spacing 16
- **Header:** QWidget with QHBoxLayout. Left: device name label (objectName "device"). Stretch. Right: battery value (objectName "value-accent"), battery state label (objectName "secondary").
- **Tabs:** QTabWidget with two tabs:
  - **Tab 1 "DPI":** QVBoxLayout, spacing 28
    - Card "Current DPI": big DPI value label + refresh button (⟳)
    - Card "Presets": row of checkable preset buttons (one per DPI preset step)
    - Card "Custom": QSpinBox (100–25600, step 50), QComboBox (LOD 1/2/3), "Apply" accent button, QCheckBox "Persist DPI in host mode"
  - **Tab 2 "Advanced":** QVBoxLayout, spacing 28
    - Card "Mode and Profile": QGridLayout, 2 columns. Row 0: "CONTROL MODE" label, "ACTIVE PROFILE" label. Row 1: mode QComboBox (Onboard/Host), profile QComboBox (Profile 1–5)
    - Card "Device": QGridLayout, 2 columns. Rows: Model (0x####), Firmware (version string)
- **Status bar:** QLabel at bottom, objectName "section" normally, "status" when an error message is shown

### Interaction model
- All D-Bus calls are async via `QDBusPendingCallWatcher`
- Battery refresh timer: every 10 seconds
- On window open: refreshes DPI, presets, profiles, device info, mode, battery
- DPI write: calls SetDPI or SetDPIPersistent depending on "Persist" checkbox, using LOD from combo
- Mode/profile changes write immediately and refresh after
- Button map tab was intentionally removed (considered filler)

## 4. Known Visual Bugs (from visual_bug_report.json)

| ID | Severity | Widget | Description |
|----|----------|--------|-------------|
| MOUSE-001 | High | Advanced tab / QTabWidget | Advanced tab content is 640px wide but QTabWidget inner width is ~592px (window 640 − 24px margins ×2). Grid layouts with 24px horizontal spacing and column stretch cause content to exceed tab width and clip at the right edge. |
| MOUSE-002 | High | Advanced tab cards | Both cards ("Mode and Profile", "Device") render at position (0,0) with size 640×480, completely overlapping each other. The tab layout does not stack cards vertically. |
| MOUSE-003 | Info | DPI tab cards | Correctly spaced at 28px gaps. No fix needed. |
| SHARED-001 | Low | All cards, buttons, combo boxes | Qt paints 1px border pixels inside the 8px card radius / 6px button radius curve. At 2–3px from corners, border color shows instead of background. Only visible at high zoom; not user-visible at normal scale. |

## 5. Complete Source Code

```python
"""
Logitech G Pro X Superlight 2 SE — PyQt6 control GUI (v1).

Contract extracted from mouse/daemon/hidpp_daemon.py (session bus):

  DBUS_NAME      = "com.logitech.HIDppDaemon"
  DBUS_PATH      = "/com/logitech/HIDppDaemon"
  DBUS_INTERFACE = "com.logitech.HIDppDaemon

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
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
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
QSpinBox, QComboBox { background-color: #14171e; border: 1px solid #252a35; border-radius: 6px; color: #e8eaed; font-size: 13px; padding: 8px 36px 8px 16px; min-height: 24px; }
QSpinBox:hover, QComboBox:hover { background-color: #1a1e28; border-color: #3a4050; }
QSpinBox:focus, QComboBox:focus { border-color: #00d4aa; }
QSpinBox:disabled, QComboBox:disabled { color: #5a5f6e; border-color: #252a35; }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox::down-arrow { image: none; border-left: 5px solid transparent; border-right: 5px solid transparent; border-top: 6px solid #9aa4b2; margin-right: 8px; }
QComboBox::down-arrow:hover { border-top-color: #00d4aa; }
QComboBox QAbstractItemView { background-color: #14171e; border: 1px solid #252a35; border-radius: 6px; color: #e8eaed; selection-background-color: #1a1e28; selection-color: #00d4aa; padding: 4px; outline: none; }
QComboBox QAbstractItemView::item { padding: 8px 12px; border-radius: 4px; margin: 1px; }
QComboBox QAbstractItemView::item:hover { background-color: #1a1e28; }
QComboBox QAbstractItemView::item:selected { background-color: #00d4aa; color: #0d0f14; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }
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
        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "logitech.png")))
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
        self.tabs.addTab(self._advanced_tab(), "Advanced")
        column.addWidget(self.tabs, 1)

        self.status = QLabel("")
        self.status.setObjectName("section")
        self.status.setWordWrap(True)
        column.addWidget(self.status)

        self._set_status()
        self._refresh_dpi()
        self._refresh_presets()
        self._refresh_profiles()
        self._refresh_device()
        self._refresh_mode()
        self._refresh_battery()
        battery_timer = QTimer(self)
        battery_timer.timeout.connect(self._refresh_battery)
        battery_timer.start(10000)

        root.layout().activate()
        hint = root.sizeHint()
        self.setFixedSize(max(640, hint.width()), max(620, hint.height()))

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
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(28)

        dpi_card, card_layout = card("Current DPI")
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
        card_layout.addLayout(row)
        layout.addWidget(dpi_card)

        presets_card, card_layout = card("Presets")
        self.preset_row = QHBoxLayout()
        self.preset_row.setSpacing(12)
        card_layout.addLayout(self.preset_row)
        self.presets = QButtonGroup(self)
        self.presets.setExclusive(True)
        layout.addWidget(presets_card)

        custom_card, card_layout = card("Custom")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.custom_dpi = QSpinBox()
        self.custom_dpi.setRange(100, 25600)
        self.custom_dpi.setSingleStep(50)
        self.custom_dpi.setValue(1600)
        self.custom_dpi.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.custom_dpi.setMinimumHeight(40)
        self.lod_combo = QComboBox()
        for lod in (1, 2, 3):
            self.lod_combo.addItem(f"LOD {lod}", lod)
        self.lod_combo.setMinimumHeight(40)
        apply_button = QPushButton("Apply")
        apply_button.setObjectName("accent")
        apply_button.setMinimumHeight(40)
        apply_button.clicked.connect(self._apply_custom)
        row.addWidget(self.custom_dpi, 1)
        row.addWidget(self.lod_combo)
        row.addWidget(apply_button)
        card_layout.addLayout(row)
        self.persist_check = QCheckBox("Persist DPI in host mode")
        card_layout.addWidget(self.persist_check)
        layout.addWidget(custom_card)

        layout.addStretch()
        return page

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

    def _advanced_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(28)

        mode_card, card_layout = card("Mode and Profile")
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        grid.setContentsMargins(0, 0, 0, 0)

        mode_label = QLabel("CONTROL MODE")
        mode_label.setObjectName("section")
        profile_label = QLabel("ACTIVE PROFILE")
        profile_label.setObjectName("section")
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Onboard (stored on mouse)", "onboard")
        self.mode_combo.addItem("Host (controlled by PC)", "host")
        self.mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.mode_combo.setMinimumHeight(40)
        self.mode_combo.currentIndexChanged.connect(self._mode_selected)
        self.profile_combo = QComboBox()
        for index in range(1, 6):
            self.profile_combo.addItem(f"Profile {index}", index - 1)
        self.profile_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.profile_combo.setMinimumHeight(40)
        self.profile_combo.currentIndexChanged.connect(self._profile_selected)

        grid.addWidget(mode_label, 0, 0)
        grid.addWidget(profile_label, 0, 1)
        grid.addWidget(self.mode_combo, 1, 0)
        grid.addWidget(self.profile_combo, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        card_layout.addLayout(grid)
        layout.addWidget(mode_card)

        device_card, card_layout = card("Device")
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        grid.setContentsMargins(0, 0, 0, 0)
        self.model_value = QLabel("—")
        self.firmware_value = QLabel("—")
        for row, (key, value) in enumerate((("Model", self.model_value), ("Firmware", self.firmware_value))):
            key_label = QLabel(key.upper())
            key_label.setObjectName("section")
            grid.addWidget(key_label, row, 0)
            grid.addWidget(value, row, 1)
        grid.setColumnStretch(1, 1)
        card_layout.addLayout(grid)
        layout.addWidget(device_card)

        layout.addStretch()
        page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return page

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
        self.model_value.setText(f"0x{int(data.get('model_id', 0)):04X}")
        self.firmware_value.setText(str(data.get("fw_version", "unknown")))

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
```

## 6. How to Run

1. Start the HID++ daemon: `systemctl --user start hidpp-daemon.service`
2. Run the GUI: `python3 gui/mouse/mouse_gui.py` or via launcher `logitech-mouse-control`
3. Dependencies: `python3-pyqt6`, `python3-dbus`, `dbus-python`, `PyQt6`

## 7. What Claude Should Improve (Visual Side)

- Fix MOUSE-001: Advanced tab content clipping — constrain card/grid width to tab inner width, remove excessive column stretch, or use scrollable content
- Fix MOUSE-002: Advanced tab cards overlapping — ensure QStackedWidget or tab layout stacks cards vertically with proper spacing
- Consider: resizable window instead of fixed size, better tab content margins, hover states on preset buttons, DPI value visualization (bar/graph), device model icon, dark-mode polish