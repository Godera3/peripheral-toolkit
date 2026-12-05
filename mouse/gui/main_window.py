#!/usr/bin/env python3
"""
Logitech HID++ Control GUI — PyQt6 frontend for hidpp-daemon.
"""
import sys
import os
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QSlider, QPushButton, QComboBox, QSpinBox, QCheckBox,
    QGroupBox, QGridLayout, QScrollArea, QMessageBox, QSystemTrayIcon,
    QMenu, QStyle, QTabWidget
)
from PyQt6.QtCore import Qt, QTimer, QSettings, pyqtSlot, QThread, pyqtSignal, QObject
from PyQt6.QtGui import QIcon, QAction, QFont
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusPendingCallWatcher, QDBusPendingReply

# ─── Constants ─────────────────────────────────────────────────────────────
DBUS_SERVICE = "org.logitech.HIDPPDaemon"
DBUS_PATH = "/org/logitech/HIDPPDaemon"
DBUS_INTERFACE = "org.logitech.HIDPPDaemon"

# ─── Colors ────────────────────────────────────────────────────────────────
ACCENT = "#00d4a4"
BG = "#0d0f14"
CARD = "#14171e"
CARD_HOVER = "#1c2028"
BORDER = "#252a35"
TEXT = "#e8eaed"
TEXT_SECONDARY = "#9aa4b2"
TEXT_MUTED = "#6b7585"
WARNING = "#ef4444"
SUCCESS = "#10b981"

def stylesheet():
    return f"""
    QWidget {{
        background-color: {BG};
        color: {TEXT};
        font-family: 'Inter', 'Segoe UI', sans-serif;
        font-size: 13px;
    }}
    QWidget#MainWindow {{
        background-color: {BG};
        border: 1px solid {BORDER};
        border-radius: 12px;
    }}
    QGroupBox {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 10px;
        margin-top: 16px;
        padding-top: 16px;
        font-weight: 600;
        color: {TEXT};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 16px;
        padding: 0 8px;
        color: {TEXT_MUTED};
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }}
    QLabel#Title {{
        font-size: 22px;
        font-weight: 700;
        color: {TEXT};
        letter-spacing: -0.5px;
    }}
    QLabel#Subtitle {{
        font-size: 12px;
        color: {TEXT_SECONDARY};
    }}
    QLabel#Badge {{
        font-size: 14px;
        font-weight: 600;
        color: #0d0f14;
        background-color: {ACCENT};
        border-radius: 16px;
        padding: 4px 14px;
        min-width: 56px;
    }}
    QLabel#Badge--dim {{
        background-color: {ACCENT}30;
        color: {ACCENT};
    }}
    QPushButton {{
        background-color: {CARD_HOVER};
        border: 1px solid {BORDER};
        border-radius: 8px;
        color: {TEXT};
        padding: 8px 16px;
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {BORDER};
        border-color: {ACCENT}80;
    }}
    QPushButton:pressed {{
        background-color: {ACCENT}30;
        border-color: {ACCENT};
    }}
    QPushButton:disabled {{
        background-color: {CARD};
        border-color: {BORDER};
        color: {TEXT_MUTED};
    }}
    QPushButton#Primary {{
        background-color: {ACCENT};
        border-color: {ACCENT};
        color: #0d0f14;
    }}
    QPushButton#Primary:hover {{
        background-color: #00e8b8;
        border-color: #00e8b8;
    }}
    QComboBox {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 8px;
        color: {TEXT};
        padding: 8px 16px;
        min-height: 20px;
    }}
    QComboBox:hover {{
        border-color: {ACCENT}80;
    }}
    QComboBox:focus {{
        border-color: {ACCENT};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox::down-arrow {{
        image: url(data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iOCIgdmlld0JveD0iMCAwIDEyIDgiIGZpbGw9Im5vbmUiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+CjxwYXRoIGQ9Ik0xIDEuNUw2IDYuNUwxMSAxLjUiIHN0cm9rZT0iIzk5YTFiMiIgc3Ryb2tlLXdpZHRoPSIyIiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz4KPC9zdmc+);
    }}
    QComboBox QAbstractItemView {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 8px;
        selection-background-color: {ACCENT}30;
        selection-color: {ACCENT};
        outline: none;
        padding: 4px;
    }}
    QComboBox QAbstractItemView::item {{
        padding: 8px 12px;
        border-radius: 6px;
        color: {TEXT};
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {CARD_HOVER};
    }}
    QSpinBox {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 8px;
        color: {TEXT};
        padding: 8px 12px;
    }}
    QSpinBox:hover {{
        border-color: {ACCENT}80;
    }}
    QSpinBox::up-button, QSpinBox::down-button {{
        border: none;
        background: transparent;
        width: 20px;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
        background: {ACCENT}20;
    }}
    QSlider::groove:horizontal {{
        border: none;
        height: 6px;
        background: {BORDER};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: {ACCENT};
        width: 18px;
        height: 18px;
        margin: -6px 0;
        border-radius: 9px;
        border: 2px solid {BG};
    }}
    QSlider::handle:horizontal:hover {{
        background: #00e8b8;
    }}
    QSlider::sub-page:horizontal {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 #00e8b8);
        border-radius: 3px;
    }}
    QCheckBox {{
        spacing: 10px;
        color: {TEXT};
        font-size: 13px;
    }}
    QCheckBox::indicator {{
        width: 20px;
        height: 20px;
        border: 2px solid {BORDER};
        border-radius: 5px;
        background: {CARD};
    }}
    QCheckBox::indicator:hover {{
        border-color: {ACCENT}80;
    }}
    QCheckBox::indicator:checked {{
        background: {ACCENT};
        border-color: {ACCENT};
        image: url(data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iOSIgdmlld0JveD0iMCAwIDEyIDkiIGZpbGw9Im5vbmUiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+CjxwYXRoIGQ9Ik0xIDQuNUw0LjUgOEwxMSAxIiBzdHJva2U9IiMwZDAwMDAiIHN0cm9rZS13aWR0aD0iMiIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+Cjwvc3ZnPg==);
    }}
    QTabWidget::pane {{
        border: 1px solid {BORDER};
        border-radius: 8px;
        background: {CARD};
    }}
    QTabBar::tab {{
        background: transparent;
        border: none;
        padding: 10px 20px;
        color: {TEXT_SECONDARY};
        font-weight: 500;
    }}
    QTabBar::tab:hover {{
        color: {TEXT};
    }}
    QTabBar::tab:selected {{
        color: {ACCENT};
        border-bottom: 2px solid {ACCENT};
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
    }}
    QScrollBar::handle:vertical {{
        background: {BORDER};
        border-radius: 4px;
        min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {ACCENT}80;
    }}
    QToolTip {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 8px;
        color: {TEXT};
        padding: 8px 12px;
        font-size: 12px;
    }}
    """

# ─── DBus Client ───────────────────────────────────────────────────────────
class DBusClient(QObject):
    battery_updated = pyqtSignal(dict)
    dpi_updated = pyqtSignal(dict)
    device_info = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.bus = QDBusConnection.systemBus()
        self.iface = None
        self._init_iface()

    def _init_iface(self):
        if not self.bus.isConnected():
            self.error.emit("Not connected to system bus")
            return
        self.iface = QDBusInterface(DBUS_SERVICE, DBUS_PATH, DBUS_INTERFACE, self.bus)
        if not self.iface.isValid():
            self.error.emit(f"Service {DBUS_SERVICE} not found")
            return

    def call_async(self, method: str, callback):
        """Call method asynchronously, call callback with result dict."""
        if not self.iface:
            return
        reply = self.iface.asyncCall(method)
        watcher = QDBusPendingCallWatcher(reply, self)
        watcher.finished.connect(lambda w: self._handle_reply(w, callback))

    def _handle_reply(self, watcher, callback):
        watcher.deleteLater()
        reply = QDBusPendingReply(watcher)
        if reply.isError():
            self.error.emit(f"{watcher.methodName()}: {reply.error().message()}")
            return
        # Try to get argument directly
        try:
            val = reply.argumentAt(0)
            if val is not None:
                callback(val)
        except Exception:
            pass

    def call_sync(self, method: str, *args):
        if not self.iface:
            return None
        reply = self.iface.call(method, *args)
        if reply.type() == QDBusPendingCallWatcher.Error:
            self.error.emit(f"{method}: {reply.errorMessage()}")
            return None
        args = reply.arguments()
        return args[0] if args else None

    def refresh_all(self):
        if not self.iface:
            return
        self.call_async("GetDeviceInfo", self.device_info.emit)
        self.call_async("GetBattery", self.battery_updated.emit)
        self.call_async("GetDPI", self.dpi_updated.emit)
        self.call_async("GetButtons", lambda d: self.device_info.emit({"buttons": d}) if "map" in d else None)

    def start_polling(self, interval=30000):
        self._timer = QTimer(self)
        self._timer.timeout.connect(lambda: self.call_async("GetBattery", self.battery_updated.emit))
        self._timer.start(interval)
        self.refresh_all()

# ─── Button Remap Widget ───────────────────────────────────────────────────
class ButtonRemapWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.button_names = ["Left", "Right", "Middle", "Back", "Forward", "DPI Up", "DPI Down", "Profile"]
        self.spinboxes = []
        self._build_ui()

    def _build_ui(self):
        layout = QGridLayout(self)
        layout.setSpacing(8)
        layout.setColumnStretch(1, 1)

        header1 = QLabel("Physical Button")
        header1.setStyleSheet(f"font-weight: 600; color: {TEXT_SECONDARY};")
        header2 = QLabel("Maps To")
        header2.setStyleSheet(f"font-weight: 600; color: {TEXT_SECONDARY};")
        layout.addWidget(header1, 0, 0)
        layout.addWidget(header2, 0, 1)

        for i, name in enumerate(self.button_names):
            lbl = QLabel(name)
            lbl.setStyleSheet(f"color: {TEXT};")
            spin = QSpinBox()
            spin.setRange(1, len(self.button_names))
            spin.setValue(i + 1)
            spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setStyleSheet("font-size: 13px;")
            self.spinboxes.append(spin)
            layout.addWidget(lbl, i + 1, 0)
            layout.addWidget(spin, i + 1, 1)

    def get_map(self) -> list:
        return [s.value() for s in self.spinboxes]

    def set_map(self, button_map: list):
        for i, val in enumerate(button_map):
            if i < len(self.spinboxes):
                self.spinboxes[i].setValue(val)

# ─── Main Window ───────────────────────────────────────────────────────────
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Logitech HID++ Control")
        self.setMinimumSize(700, 550)
        self.setObjectName("MainWindow")

        self.settings = QSettings("Godera3", "LogitechHIDPP")
        self.client = None
        self._build_ui()
        self._setup_tray()
        self._connect_dbus()

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 18, 20, 20)
        main_layout.setSpacing(14)

        # Header
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(QLabel("LOGITECH HID++ CONTROL", objectName="Title"))
        self.status_label = QLabel("Connecting to daemon…", objectName="Subtitle")
        titles.addWidget(self.status_label)
        header.addLayout(titles)
        header.addStretch()

        self.refresh_btn = QPushButton("⟳")
        self.refresh_btn.setFixedSize(28, 28)
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setStyleSheet("background: transparent; border: 1px solid #313244; border-radius: 14px; color: white; font-weight: bold;")
        self.refresh_btn.clicked.connect(self._refresh_all)
        header.addWidget(self.refresh_btn)

        self.batt_badge = QLabel("--%", objectName="Badge")
        self.batt_badge.setToolTip("Battery level")
        header.addWidget(self.batt_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        main_layout.addLayout(header)

        # Tabs
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs, 1)

        self._build_dpi_tab()
        self._build_buttons_tab()
        self._build_profiles_tab()
        self._build_advanced_tab()

        # Apply saved settings
        self._load_settings()

    def _build_dpi_tab(self):
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tab)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.addTab(scroll, "DPI / Sensitivity")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        # Current DPI
        dpi_group = QGroupBox("Current DPI")
        dpi_layout = QGridLayout(dpi_group)
        dpi_layout.setSpacing(12)

        self.dpi_x_label = QLabel("X: --")
        self.dpi_y_label = QLabel("Y: --")
        self.dpi_lod_label = QLabel("LOD: --")
        for lbl in (self.dpi_x_label, self.dpi_y_label, self.dpi_lod_label):
            lbl.setStyleSheet(f"font-size: 24px; font-weight: 600; color: {ACCENT};")
        dpi_layout.addWidget(QLabel("X DPI"), 0, 0)
        dpi_layout.addWidget(self.dpi_x_label, 1, 0)
        dpi_layout.addWidget(QLabel("Y DPI"), 0, 1)
        dpi_layout.addWidget(self.dpi_y_label, 1, 1)
        dpi_layout.addWidget(QLabel("Lift-Off Distance"), 0, 2)
        dpi_layout.addWidget(self.dpi_lod_label, 1, 2)
        layout.addWidget(dpi_group)

        # DPI Presets
        preset_group = QGroupBox("DPI Presets")
        preset_layout = QVBoxLayout(preset_group)
        preset_layout.setSpacing(8)

        self.preset_combo = QComboBox()
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        preset_layout.addWidget(self.preset_combo)

        # Custom DPI
        custom_group = QGroupBox("Custom DPI")
        custom_layout = QGridLayout(custom_group)
        custom_layout.setSpacing(10)

        custom_layout.addWidget(QLabel("DPI Value"), 0, 0)
        self.custom_dpi = QSpinBox()
        self.custom_dpi.setRange(100, 25600)
        self.custom_dpi.setSingleStep(50)
        self.custom_dpi.setValue(1600)
        custom_layout.addWidget(self.custom_dpi, 0, 1)

        custom_layout.addWidget(QLabel("LOD"), 0, 2)
        self.custom_lod = QSpinBox()
        self.custom_lod.setRange(1, 3)
        self.custom_lod.setValue(2)
        custom_layout.addWidget(self.custom_lod, 0, 3)

        self.apply_dpi_btn = QPushButton("Apply Custom DPI", objectName="Primary")
        self.apply_dpi_btn.clicked.connect(self._apply_custom_dpi)
        custom_layout.addWidget(self.apply_dpi_btn, 0, 4)
        layout.addWidget(preset_group)
        layout.addWidget(custom_group)

    def _build_buttons_tab(self):
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tab)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.addTab(scroll, "Button Mapping")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        btn_group = QGroupBox("Button Remapping")
        btn_layout = QVBoxLayout(btn_group)

        self.button_widget = ButtonRemapWidget()
        btn_layout.addWidget(self.button_widget)

        btn_actions = QHBoxLayout()
        self.read_btn_map = QPushButton("Read Current Map")
        self.read_btn_map.clicked.connect(self._read_button_map)
        self.write_btn_map = QPushButton("Write Map", objectName="Primary")
        self.write_btn_map.clicked.connect(self._write_button_map)
        self.reset_btn_map = QPushButton("Reset to Default")
        self.reset_btn_map.clicked.connect(self._reset_button_map)
        btn_actions.addWidget(self.read_btn_map)
        btn_actions.addWidget(self.write_btn_map)
        btn_actions.addWidget(self.reset_btn_map)
        btn_actions.addStretch()
        btn_layout.addLayout(btn_actions)
        layout.addWidget(btn_group)

    def _build_profiles_tab(self):
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tab)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.addTab(scroll, "Profiles / Mode")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        # Mode
        mode_group = QGroupBox("Operation Mode")
        mode_layout = QHBoxLayout(mode_group)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Onboard", "Host"])
        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)
        mode_layout.addWidget(QLabel("Mode:"))
        mode_layout.addWidget(self.mode_combo)
        mode_layout.addStretch()
        layout.addWidget(mode_group)

        # Active Profile
        profile_group = QGroupBox("Onboard Profile")
        profile_layout = QHBoxLayout(profile_group)
        self.profile_spin = QSpinBox()
        self.profile_spin.setRange(1, 5)
        self.profile_spin.valueChanged.connect(self._on_profile_changed)
        profile_layout.addWidget(QLabel("Active Profile:"))
        profile_layout.addWidget(self.profile_spin)
        profile_layout.addStretch()
        layout.addWidget(profile_group)

        layout.addStretch()

    def _build_advanced_tab(self):
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tab)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.addTab(scroll, "Advanced")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        # Report Rate
        rate_group = QGroupBox("Report Rate (Polling Rate)")
        rate_layout = QHBoxLayout(rate_group)
        self.rate_combo = QComboBox()
        self.rate_combo.addItems(["125 Hz", "250 Hz", "500 Hz", "1000 Hz", "2000 Hz", "4000 Hz", "8000 Hz"])
        self.rate_combo.setCurrentText("1000 Hz")
        self.rate_combo.setEnabled(False)  # Wire format not fully reversed
        rate_layout.addWidget(QLabel("Rate:"))
        rate_layout.addWidget(self.rate_combo)
        rate_layout.addStretch()
        layout.addWidget(rate_group)

        # Wireless Status
        wireless_group = QGroupBox("Wireless Status")
        wireless_layout = QVBoxLayout(wireless_group)
        self.wireless_label = QLabel("Querying…")
        self.wireless_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-family: monospace;")
        wireless_layout.addWidget(self.wireless_label)
        layout.addWidget(wireless_group)

        # Device Info
        info_group = QGroupBox("Device Information")
        info_layout = QVBoxLayout(info_group)
        self.device_info_label = QLabel("Connecting…")
        self.device_info_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-family: monospace;")
        info_layout.addWidget(self.device_info_label)
        layout.addWidget(info_group)

        layout.addStretch()

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self.tray.setToolTip("Logitech HID++ Control")
        menu = QMenu()
        show = menu.addAction("Show")
        show.triggered.connect(self.show_normal)
        menu.addSeparator()
        quit = menu.addAction("Quit")
        quit.triggered.connect(QApplication.instance().quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: r == QSystemTrayIcon.ActivationReason.DoubleClick and self.show_normal())
        self.tray.show()

    def show_normal(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _connect_dbus(self):
        self.client = DBusClient()
        self.client.battery_updated.connect(self._on_battery)
        self.client.dpi_updated.connect(self._on_dpi)
        self.client.device_info.connect(self._on_device_info)
        self.client.error.connect(self._on_error)
        self.client.start_polling()

    def _refresh_all(self):
        if self.client and self.client.iface:
            self.client.refresh_all()

    @pyqtSlot(dict)
    def _on_battery(self, data):
        level = data.get("level", -1)
        charging = data.get("charging", False)
        connected = data.get("connected", False)

        if not connected or level < 0:
            self.batt_badge.setText("--%")
            self.batt_badge.setStyleSheet("color: #888888;")
        else:
            self.batt_badge.setText(f"{level}%")
            color = WARNING if level < 20 else "#f59e0b" if level < 50 else SUCCESS
            if charging:
                color = ACCENT
            self.batt_badge.setStyleSheet(f"background-color: {color}; color: #0d0f14;")

    @pyqtSlot(dict)
    def _on_dpi(self, data):
        x = data.get("dpi_x", 0)
        y = data.get("dpi_y", 0)
        lod = data.get("lod", 0)
        self.dpi_x_label.setText(f"X: {x}")
        self.dpi_y_label.setText(f"Y: {y}")
        self.dpi_lod_label.setText(f"LOD: {lod}")

    @pyqtSlot(dict)
    def _on_device_info(self, data):
        name = data.get("name", "Unknown")
        model = data.get("model_id", 0)
        fw = data.get("fw_version", "?")
        self.status_label.setText(f"Connected · {name}")
        self.device_info_label.setText(f"Model: {model:04X}\nFirmware: {fw}")

        # Update presets if available
        if "presets" in data:
            self._update_presets(data["presets"])

    @pyqtSlot(dict)
    def _on_buttons(self, data):
        btn_map = data.get("map", [])
        if btn_map:
            self.button_widget.set_map(btn_map)

    @pyqtSlot(str)
    def _on_error(self, msg):
        self.status_label.setText(f"Error: {msg}")
        self.status_label.setStyleSheet(f"color: {WARNING};")

    def _update_presets(self, presets: list):
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        for dpi in presets:
            self.preset_combo.addItem(f"{dpi} DPI", dpi)
        self.preset_combo.blockSignals(False)

    def _on_preset_selected(self, idx):
        if idx >= 0:
            dpi = self.preset_combo.itemData(idx)
            self.custom_dpi.setValue(dpi)

    def _apply_custom_dpi(self):
        dpi = self.custom_dpi.value()
        lod = self.custom_lod.value()
        if self.client:
            ok = self.client.call_sync("SetDPI", dpi, lod)
            if ok:
                self.status_label.setText(f"DPI set to {dpi} (LOD {lod})")
            else:
                self.status_label.setText("Failed to set DPI")

    def _read_button_map(self):
        if self.client:
            result = self.client.call_sync("GetButtons")
            if result and "map" in result:
                self.button_widget.set_map(result["map"])
                self.status_label.setText("Button map loaded")

    def _write_button_map(self):
        btn_map = self.button_widget.get_map()
        if self.client:
            ok = self.client.call_sync("SetButtonMap", btn_map)
            if ok:
                self.status_label.setText("Button map written")
            else:
                self.status_label.setText("Failed to write button map")

    def _reset_button_map(self):
        default = list(range(1, len(self.button_widget.button_names) + 1))
        self.button_widget.set_map(default)

    def _on_mode_changed(self, mode: str):
        if self.client:
            ok = self.client.call_sync("SetMode", mode.lower())
            if ok:
                self.status_label.setText(f"Mode: {mode}")

    def _on_profile_changed(self, profile: int):
        if self.client:
            ok = self.client.call_sync("SetActiveProfile", profile)
            if ok:
                self.status_label.setText(f"Profile: {profile}")

    def _load_settings(self):
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

    def closeEvent(self, e):
        if self.tray.isVisible():
            e.ignore()
            self.hide()
            self.tray.showMessage("Logitech HID++", "Minimized to tray", QSystemTrayIcon.MessageIcon.Information, 2000)
        else:
            self.settings.setValue("geometry", self.saveGeometry())
            super().closeEvent(e)

def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(stylesheet())
    w = MainWindow()
    w.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()