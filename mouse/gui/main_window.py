#!/usr/bin/env python3
"""
Logitech HID++ Control GUI — PyQt6 frontend for hidpp-daemon.
Premium dark theme with Logitech G-inspired design.
"""
import sys
import os
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QSlider, QPushButton, QComboBox, QSpinBox, QCheckBox,
    QGroupBox, QGridLayout, QScrollArea, QMessageBox, QSystemTrayIcon,
    QMenu, QStyle, QTabWidget, QFrame, QSizePolicy
)
from PyQt6.QtCore import Qt, QTimer, QSettings, pyqtSlot, pyqtSignal, QObject, QPropertyAnimation, QEasingCurve, QRect, QPoint
from PyQt6.QtGui import QIcon, QAction, QFont, QColor, QCursor
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusPendingCallWatcher, QDBusPendingReply

import theme
from theme import (
    Colors, Fonts, Space, Radius, Animations,
    card, card_shadow, elevated_shadow,
    ColorPicker, AnimatedBadge, get_battery_color,
    setup_theme
)

# ─── Constants ─────────────────────────────────────────────────────────────
DBUS_SERVICE = "org.logitech.HIDPPDaemon"
DBUS_PATH = "/org/logitech/HIDPPDaemon"
DBUS_INTERFACE = "org.logitech.HIDPPDaemon"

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

# ─── Custom Widgets ────────────────────────────────────────────────────────
class HoverButton(QPushButton):
    """Button with smooth hover animation."""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._hover = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
    
    def enterEvent(self, e):
        self._hover = True
        super().enterEvent(e)
    
    def leaveEvent(self, e):
        self._hover = False
        super().leaveEvent(e)

class SectionHeader(QWidget):
    """Section header with title and optional action."""
    
    def __init__(self, title: str, action=None, action_text="", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        
        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("Caption")
        self.title_label.setStyleSheet("font-weight: 600; letter-spacing: 0.5px;")
        layout.addWidget(self.title_label)
        
        layout.addStretch()
        
        if action and action_text:
            self.action_btn = QPushButton(action_text, objectName="Ghost")
            self.action_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.action_btn.clicked.connect(action)
            layout.addWidget(self.action_btn)

class DPILevelIndicator(QWidget):
    """Visual DPI level indicator with segments."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(8)
        self._level = 0  # 0-4
        self._max_level = 4
    
    def set_level(self, level: int):
        self._level = min(max(level, 0), self._max_level)
        self.update()
    
    def paintEvent(self, event):
        from PyQt6.QtGui import QPainter, QBrush, QPen
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        w = self.width()
        h = self.height()
        seg_w = (w - (self._max_level - 1) * 4) / self._max_level
        
        for i in range(self._max_level):
            x = i * (seg_w + 4)
            rect = QRect(int(x), 0, int(seg_w), h)
            
            if i < self._level:
                # Filled segment
                color = Colors.ACCENT if self._level > 2 else Colors.BAT_LOW
                painter.setBrush(QBrush(color))
                painter.setPen(Qt.PenStyle.NoPen)
            else:
                # Empty segment
                painter.setBrush(QBrush(Colors.BORDER))
                painter.setPen(Qt.PenStyle.NoPen)
            
            painter.drawRoundedRect(rect, 3, 3)

# ─── Main Window ───────────────────────────────────────────────────────────
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Logitech HID++ Control")
        self.setMinimumSize(720, 580)
        self.setObjectName("MainWindow")
        
        self.settings = QSettings("Godera3", "LogitechHIDPP")
        self.client = None
        self._animating = False
        
        self._build_ui()
        self._setup_tray()
        self._connect_dbus()
        self._load_settings()
        
        # Fade in
        self.setWindowOpacity(0)
        QTimer.singleShot(50, self._fade_in)
    
    def _fade_in(self):
        anim = QPropertyAnimation(self, b"windowOpacity")
        anim.setDuration(Animations.NORMAL)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(Animations.EASE)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(Space.XL, Space.LG, Space.XL, Space.LG)
        main_layout.setSpacing(Space.LG)

        # Header
        header = QHBoxLayout()
        header.setSpacing(Space.LG)
        
        titles = QVBoxLayout()
        titles.setSpacing(Space.XS)
        titles.addWidget(QLabel("LOGITECH HID++", objectName="Title"))
        self.status_label = QLabel("Connecting to daemon…", objectName="Subtitle")
        titles.addWidget(self.status_label)
        header.addLayout(titles)
        header.addStretch()

        self.refresh_btn = QPushButton("⟳", objectName="IconButton")
        self.refresh_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.refresh_btn.setToolTip("Refresh all")
        self.refresh_btn.clicked.connect(self._refresh_all)
        header.addWidget(self.refresh_btn)

        self.batt_badge = AnimatedBadge()
        self.batt_badge.setToolTip("Battery level")
        header.addWidget(self.batt_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        main_layout.addLayout(header)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        main_layout.addWidget(self.tabs, 1)

        self._build_dpi_tab()
        self._build_buttons_tab()
        self._build_profiles_tab()
        self._build_advanced_tab()

    def _build_dpi_tab(self):
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tab)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.addTab(scroll, "DPI / Sensitivity")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(Space.LG, Space.LG, Space.LG, Space.LG)
        layout.setSpacing(Space.LG)

        # Current DPI Card
        dpi_card, dpi_layout = card("Current DPI")
        dpi_grid = QGridLayout()
        dpi_grid.setSpacing(Space.LG)
        
        self.dpi_x_label = QLabel("X: —")
        self.dpi_y_label = QLabel("Y: —")
        self.dpi_lod_label = QLabel("LOD: —")
        
        for lbl in (self.dpi_x_label, self.dpi_y_label, self.dpi_lod_label):
            lbl.setStyleSheet("font-size: 28px; font-weight: 700;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        dpi_grid.addWidget(QLabel("X DPI", objectName="Caption"), 0, 0)
        dpi_grid.addWidget(self.dpi_x_label, 1, 0)
        dpi_grid.addWidget(QLabel("Y DPI", objectName="Caption"), 0, 1)
        dpi_grid.addWidget(self.dpi_y_label, 1, 1)
        dpi_grid.addWidget(QLabel("Lift-Off", objectName="Caption"), 0, 2)
        dpi_grid.addWidget(self.dpi_lod_label, 1, 2)
        dpi_layout.addLayout(dpi_grid)
        layout.addWidget(dpi_card)

        # Visual DPI indicator
        indicator_card, ind_layout = card("Sensitivity")
        self.dpi_indicator = DPILevelIndicator()
        ind_layout.addWidget(self.dpi_indicator)
        
        ind_labels = QHBoxLayout()
        ind_labels.addWidget(QLabel("Low", objectName="Caption"))
        ind_labels.addStretch()
        ind_labels.addWidget(QLabel("High", objectName="Caption"))
        ind_layout.addLayout(ind_labels)
        layout.addWidget(indicator_card)

        # DPI Presets
        preset_card, preset_layout = card("DPI Presets")
        preset_row = QHBoxLayout()
        preset_row.setSpacing(Space.SM)
        
        self.preset_buttons = []
        for dpi in [400, 800, 1200, 1600, 2400, 3200]:
            btn = QPushButton(f"{dpi}", objectName="Toggle", checkable=True)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setMinimumHeight(36)
            btn.setProperty("dpi", dpi)
            btn.clicked.connect(lambda checked, d=dpi: self._on_preset_clicked(d))
            preset_row.addWidget(btn)
            self.preset_buttons.append(btn)
        preset_layout.addLayout(preset_row)
        layout.addWidget(preset_card)

        # Custom DPI
        custom_card, custom_layout = card("Custom DPI")
        custom_grid = QGridLayout()
        custom_grid.setSpacing(Space.MD)

        custom_grid.addWidget(QLabel("DPI Value", objectName="Caption"), 0, 0)
        self.custom_dpi = QSpinBox()
        self.custom_dpi.setRange(100, 25600)
        self.custom_dpi.setSingleStep(50)
        self.custom_dpi.setValue(1600)
        custom_grid.addWidget(self.custom_dpi, 0, 1)

        custom_grid.addWidget(QLabel("LOD", objectName="Caption"), 0, 2)
        self.custom_lod = QSpinBox()
        self.custom_lod.setRange(1, 3)
        self.custom_lod.setValue(2)
        custom_grid.addWidget(self.custom_lod, 0, 3)

        self.apply_dpi_btn = QPushButton("Apply Custom DPI", objectName="Primary")
        self.apply_dpi_btn.clicked.connect(self._apply_custom_dpi)
        custom_grid.addWidget(self.apply_dpi_btn, 0, 4)
        
        custom_layout.addLayout(custom_grid)
        layout.addWidget(custom_card)
        layout.addStretch()

    def _build_buttons_tab(self):
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tab)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.addTab(scroll, "Button Mapping")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(Space.LG, Space.LG, Space.LG, Space.LG)
        layout.setSpacing(Space.LG)

        btn_card, btn_layout = card("Button Remapping", elevated=True)
        
        # Button grid
        grid = QGridLayout()
        grid.setSpacing(Space.MD)
        grid.setColumnStretch(1, 1)
        
        header1 = QLabel("Physical Button")
        header1.setObjectName("Caption")
        header1.setStyleSheet("font-weight: 600;")
        header2 = QLabel("Maps To")
        header2.setObjectName("Caption")
        header2.setStyleSheet("font-weight: 600;")
        grid.addWidget(header1, 0, 0)
        grid.addWidget(header2, 0, 1)
        
        self.button_names = ["Left Click", "Right Click", "Middle", "Back", "Forward", "DPI Up", "DPI Down", "Profile"]
        self.button_spins = []
        
        for i, name in enumerate(self.button_names):
            lbl = QLabel(name)
            lbl.setStyleSheet("color: #b8bcc8;")
            spin = QSpinBox()
            spin.setRange(1, 8)
            spin.setValue(i + 1)
            spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setStyleSheet("font-size: 13px; font-weight: 500;")
            spin.setFixedWidth(80)
            self.button_spins.append(spin)
            grid.addWidget(lbl, i + 1, 0)
            grid.addWidget(spin, i + 1, 1)
        
        btn_layout.addLayout(grid)
        
        # Actions
        actions = QHBoxLayout()
        actions.setSpacing(Space.SM)
        
        self.read_btn_map = QPushButton("Read Current")
        self.read_btn_map.clicked.connect(self._read_button_map)
        self.write_btn_map = QPushButton("Write Map", objectName="Primary")
        self.write_btn_map.clicked.connect(self._write_button_map)
        self.reset_btn_map = QPushButton("Reset to Default", objectName="Ghost")
        self.reset_btn_map.clicked.connect(self._reset_button_map)
        
        actions.addWidget(self.read_btn_map)
        actions.addWidget(self.write_btn_map)
        actions.addWidget(self.reset_btn_map)
        actions.addStretch()
        btn_layout.addLayout(actions)
        layout.addWidget(btn_card)
        layout.addStretch()

    def _build_profiles_tab(self):
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tab)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.addTab(scroll, "Profiles / Mode")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(Space.LG, Space.LG, Space.LG, Space.LG)
        layout.setSpacing(Space.LG)

        # Mode Card
        mode_card, mode_layout = card("Operation Mode")
        
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Mode:", objectName="Caption"))
        
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Onboard (Stored on mouse)", "Host (Controlled by PC)"])
        self.mode_combo.setCurrentIndex(0)  # Onboard
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_row.addWidget(self.mode_combo)
        mode_row.addStretch()
        mode_layout.addLayout(mode_row)
        layout.addWidget(mode_card)

        # Profile Card
        profile_card, profile_layout = card("Active Profile")
        profile_row = QHBoxLayout()
        profile_row.addWidget(QLabel("Profile:", objectName="Caption"))
        
        self.profile_spin = QSpinBox()
        self.profile_spin.setRange(1, 5)
        self.profile_spin.setValue(1)
        self.profile_spin.setFixedWidth(80)
        self.profile_spin.valueChanged.connect(self._on_profile_changed)
        profile_row.addWidget(self.profile_spin)
        profile_row.addStretch()
        profile_layout.addLayout(profile_row)
        layout.addWidget(profile_card)

        # Quick profile buttons
        quick_card, quick_layout = card("Quick Switch")
        quick_row = QHBoxLayout()
        quick_row.setSpacing(Space.SM)
        for i in range(1, 6):
            btn = QPushButton(f"P{i}", objectName="Toggle", checkable=True)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setFixedSize(44, 36)
            btn.setProperty("profile", i)
            btn.clicked.connect(lambda checked, p=i: self._quick_profile(p))
            quick_row.addWidget(btn)
        quick_layout.addLayout(quick_row)
        layout.addWidget(quick_card)
        layout.addStretch()

    def _build_advanced_tab(self):
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tab)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.addTab(scroll, "Advanced")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(Space.LG, Space.LG, Space.LG, Space.LG)
        layout.setSpacing(Space.LG)

        # Report Rate
        rate_card, rate_layout = card("Report Rate (Polling Rate)")
        rate_row = QHBoxLayout()
        rate_row.addWidget(QLabel("Rate:", objectName="Caption"))
        self.rate_combo = QComboBox()
        self.rate_combo.addItems(["125 Hz", "250 Hz", "500 Hz", "1000 Hz", "2000 Hz", "4000 Hz", "8000 Hz"])
        self.rate_combo.setCurrentText("1000 Hz")
        self.rate_combo.setEnabled(False)
        self.rate_combo.setToolTip("Wire format not yet reversed — coming soon")
        rate_row.addWidget(self.rate_combo)
        rate_row.addStretch()
        rate_layout.addLayout(rate_row)
        layout.addWidget(rate_card)

        # Wireless Status
        wireless_card, wireless_layout = card("Wireless Status")
        self.wireless_label = QLabel("Querying…", objectName="Mono")
        self.wireless_label.setStyleSheet("font-family: monospace;")
        wireless_layout.addWidget(self.wireless_label)
        layout.addWidget(wireless_card)

        # Device Info
        info_card, info_layout = card("Device Information")
        self.device_info_label = QLabel("Connecting…", objectName="Mono")
        self.device_info_label.setStyleSheet("font-family: monospace;")
        info_layout.addWidget(self.device_info_label)
        layout.addWidget(info_card)

        # About
        about_card, about_layout = card("About")
        about_text = QLabel(
            "Logitech HID++ Control v2.0\n"
            "Reverse-engineered native Linux driver\n"
            "for Logitech G Pro X Superlight 2 SE\n\n"
            "Built with PyQt6 • D-Bus • hidraw"
        )
        about_text.setObjectName("Caption")
        about_text.setWordWrap(True)
        about_text.setStyleSheet("line-height: 1.6;")
        about_layout.addWidget(about_text)
        layout.addWidget(about_card)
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
        
        self.batt_badge.set_state(level, charging)
        
        if not connected or level < 0:
            self.batt_badge.setStyleSheet("color: #888888;")
        else:
            color = get_battery_color(level, charging).name()
            self.batt_badge.setStyleSheet(f"background-color: {color}; color: #0a0c10;")

    @pyqtSlot(dict)
    def _on_dpi(self, data):
        x = data.get("dpi_x", 0)
        y = data.get("dpi_y", 0)
        lod = data.get("lod", 0)
        
        self.dpi_x_label.setText(f"X: {x}")
        self.dpi_y_label.setText(f"Y: {y}")
        self.dpi_lod_label.setText(f"LOD: {lod}")
        
        # Update visual indicator
        presets = [400, 800, 1200, 1600, 2400, 3200]
        level = 0
        for i, p in enumerate(presets):
            if x <= p:
                level = i + 1
                break
        self.dpi_indicator.set_level(level)
        
        # Update preset buttons
        for btn in self.preset_buttons:
            dpi = btn.property("dpi")
            btn.setChecked(dpi == x)

    @pyqtSlot(dict)
    def _on_device_info(self, data):
        name = data.get("name", "Unknown")
        model = data.get("model_id", 0)
        fw = data.get("fw_version", "?")
        
        if "buttons" in data:
            btn_map = data["buttons"].get("map", [])
            if btn_map:
                for i, val in enumerate(btn_map):
                    if i < len(self.button_spins):
                        self.button_spins[i].setValue(val)
        
        # Clean up name (sometimes has control chars)
        clean_name = name.replace('\x15', '').strip()
        self.status_label.setText(f"Connected • {clean_name}")
        self.device_info_label.setText(f"Model: {model:04X}\nFirmware: {fw}")

    @pyqtSlot(str)
    def _on_error(self, msg):
        self.status_label.setText(f"Error: {msg}")
        self.status_label.setStyleSheet(f"color: {Colors.DANGER.name()};")

    def _on_preset_clicked(self, dpi: int):
        # Uncheck others
        for btn in self.preset_buttons:
            if btn.property("dpi") != dpi:
                btn.setChecked(False)
        
        # Apply if sender is checked
        sender = self.sender()
        if sender and sender.isChecked():
            self.custom_dpi.setValue(dpi)
            self._apply_custom_dpi()

    def _apply_custom_dpi(self):
        dpi = self.custom_dpi.value()
        lod = self.custom_lod.value()
        if self.client:
            ok = self.client.call_sync("SetDPI", dpi, lod)
            if ok:
                self.status_label.setText(f"DPI set to {dpi} (LOD {lod})")
                self.status_label.setStyleSheet(f"color: {Colors.SUCCESS.name()};")
            else:
                self.status_label.setText("Failed to set DPI")
                self.status_label.setStyleSheet(f"color: {Colors.DANGER.name()};")

    def _read_button_map(self):
        if self.client:
            result = self.client.call_sync("GetButtons")
            if result and "map" in result:
                self.button_widget.set_map(result["map"])
                self.status_label.setText("Button map loaded")

    def _write_button_map(self):
        btn_map = [s.value() for s in self.button_spins]
        if self.client:
            ok = self.client.call_sync("SetButtonMap", btn_map)
            if ok:
                self.status_label.setText("Button map written")
                self.status_label.setStyleSheet(f"color: {Colors.SUCCESS.name()};")
            else:
                self.status_label.setText("Failed to write button map")
                self.status_label.setStyleSheet(f"color: {Colors.DANGER.name()};")

    def _reset_button_map(self):
        default = list(range(1, len(self.button_names) + 1))
        for i, spin in enumerate(self.button_spins):
            spin.setValue(default[i])

    def _on_mode_changed(self, index: int):
        mode = "host" if index == 1 else "onboard"
        if self.client:
            ok = self.client.call_sync("SetMode", mode)
            if ok:
                self.status_label.setText(f"Mode: {mode.title()}")

    def _on_profile_changed(self, profile: int):
        if self.client:
            ok = self.client.call_sync("SetActiveProfile", profile)
            if ok:
                self.status_label.setText(f"Profile: {profile}")

    def _quick_profile(self, profile: int):
        self.profile_spin.setValue(profile)
        self._on_profile_changed(profile)

    def _load_settings(self):
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

    def closeEvent(self, e):
        if self.tray.isVisible():
            e.ignore()
            self.hide()
            self.tray.showMessage(
                "Logitech HID++",
                "Minimized to tray",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )
        else:
            self.settings.setValue("geometry", self.saveGeometry())
            super().closeEvent(e)

def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    theme.setup_theme(app)
    
    w = MainWindow()
    w.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()