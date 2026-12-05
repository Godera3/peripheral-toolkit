import sys
import os
import json
import logging
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, 
    QLabel, QSlider, QPushButton, QButtonGroup, QCheckBox,
    QSystemTrayIcon, QMenu, QStyle, QMessageBox, QColorDialog
)
from PyQt6.QtCore import Qt, QTimer, QSettings, QCoreApplication, pyqtSlot
from PyQt6.QtGui import QIcon, QAction, QColor
from theme import stylesheet, ACCENT, card, MUTED, ColorPicker
import backend
from workers import (
    BatteryWorker, HidDongleWorker, BluezWatcher, 
    StatusResolver, State
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("barracuda-gui")

class HeadsetWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Razer Barracuda X Chroma")
        self.setFixedWidth(520)
        
        # Settings for persistence
        self.settings = QSettings("Godera3", "BarracudaGUI")
        
        # Config file for hardware state
        self.config_file = os.path.expanduser("~/.config/barracuda-gui.json")
        self.last_volume = 80
        self.battery_worker = None
        self._is_closing = False
        self._start_minimized = self.settings.value("start_minimized", False, type=bool)
        
        # Load BT MAC from settings or use default
        self.bt_mac = self.settings.value("bt_mac", "44:5E:CD:5A:EB:7A")
        self.bt_adapter = self.settings.value("bt_adapter", "hci0")
        
        self._setup_ui()
        self._setup_tray()
        self._setup_workers()
        self._load_config()
        self._apply_startup_state()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 20)
        root.setSpacing(14)

        # ── 1. Header ──────────────────────────────────────────────────
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(QLabel("BARRACUDA X CHROMA", objectName="Title"))
        
        self.status_label = QLabel("Checking...", objectName="Subtitle")
        self.status_label.setStyleSheet("color: #bdc3c7;")
        titles.addWidget(self.status_label)
        header.addLayout(titles)
        header.addStretch()
        
        self.refresh_btn = QPushButton("⟳")
        self.refresh_btn.setFixedSize(28, 28)
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setStyleSheet("background: transparent; border: 1px solid #313244; border-radius: 14px; color: white; font-weight: bold;")
        self.refresh_btn.clicked.connect(self.force_sync)
        self.refresh_btn.setToolTip("Force refresh battery and connection status")
        header.addWidget(self.refresh_btn)

        self.batt_label = QLabel("--%", objectName="Badge")
        self.batt_label.setToolTip("Battery level")
        header.addWidget(self.batt_label, alignment=Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)

        # ── 2. Audio EQ ────────────────────────────────────────────────
        eq_card, eq_layout = card("Audio EQ")
        eq_row = QHBoxLayout()
        eq_row.setSpacing(8)
        self.eq_group = QButtonGroup(self)
        
        # Order matches core.py EQ_MODES: game, music, movie, custom
        eq_modes = ["Game", "Music", "Movie", "Custom"]
        self._eq_mode_map = {0: "game", 1: "music", 2: "movie", 3: "custom"}
        for i, mode in enumerate(eq_modes):
            btn = QPushButton(mode, objectName="Effect", checkable=True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(34)
            self.eq_group.addButton(btn, i)
            eq_row.addWidget(btn)
            
        self.eq_group.button(0).setChecked(True)
        self.eq_group.idClicked.connect(self.on_eq_changed)
        eq_layout.addLayout(eq_row)
        root.addWidget(eq_card)

        # ── 3. Sidetone ────────────────────────────────────────────────
        st_card, st_layout = card("Echo Volume (Sidetone)")
        
        st_header = QHBoxLayout()
        st_header.addWidget(QLabel("Sidetone / Mic Monitoring"))
        st_header.addStretch()
        self.st_val_label = QLabel("--%")
        self.st_val_label.setStyleSheet(f"color: {MUTED}; font-weight: bold;")
        st_header.addWidget(self.st_val_label)
        st_layout.addLayout(st_header)
        
        self.st_slider = QSlider(Qt.Orientation.Horizontal)
        self.st_slider.setRange(0, 100)
        self.st_slider.setValue(80)
        self.st_slider.valueChanged.connect(self.on_sidetone_slider)
        self.st_slider.setToolTip("Adjust sidetone volume (requires Smart Sidetone enabled)")
        st_layout.addWidget(self.st_slider)
        
        self.st_status_label = QLabel("")
        self.st_status_label.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        st_layout.addWidget(self.st_status_label)
        
        smart_row = QHBoxLayout()
        smart_row.addWidget(QLabel("Smart Sidetone (Auto-adjust on voice activity)"))
        smart_row.addStretch()
        self.smart_toggle = QCheckBox()
        self.smart_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.smart_toggle.toggled.connect(self.on_smart_toggle)
        smart_row.addWidget(self.smart_toggle)
        st_layout.addLayout(smart_row)
        
        root.addWidget(st_card)

        # ── 4. Chroma Lighting ─────────────────────────────────────────
        chroma_card, chroma_layout = card("Chroma Lighting")
        
        light_row = QHBoxLayout()
        light_row.addWidget(QLabel("Lighting"))
        light_row.addStretch()
        self.light_toggle = QCheckBox()
        self.light_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.light_toggle.toggled.connect(self.on_lights_toggled)
        light_row.addWidget(self.light_toggle)
        chroma_layout.addLayout(light_row)
        
        self.color_picker = ColorPicker("#00ff00")
        self.color_picker.colorChanged.connect(self.on_color_changed)
        chroma_layout.addWidget(self.color_picker)
        
        # Custom color button
        custom_color_row = QHBoxLayout()
        custom_color_row.addStretch()
        self.custom_color_btn = QPushButton("Custom Color…")
        self.custom_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.custom_color_btn.clicked.connect(self.open_custom_color_picker)
        custom_color_row.addWidget(self.custom_color_btn)
        chroma_layout.addLayout(custom_color_row)
        
        root.addWidget(chroma_card)

        # ── 5. Device Info ─────────────────────────────────────────────
        info_card, info_layout = card("Device Info")
        self.fw_label = QLabel("Firmware: Unknown")
        self.fw_label.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        info_layout.addWidget(self.fw_label)
        self.link_label = QLabel("Link: Unknown")
        self.link_label.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        info_layout.addWidget(self.link_label)
        root.addWidget(info_card)
        
        root.addStretch()

    def _setup_tray(self):
        """Setup system tray icon for minimize-to-tray functionality."""
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self.tray_icon.setToolTip("Razer Barracuda X Chroma")
        
        tray_menu = QMenu()
        show_action = tray_menu.addAction("Show")
        show_action.triggered.connect(self.show_normal)
        tray_menu.addSeparator()
        quit_action = tray_menu.addAction("Quit")
        quit_action.triggered.connect(QApplication.instance().quit)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_normal()

    def show_normal(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _setup_workers(self):
        # HID dongle worker
        self.hid_worker = HidDongleWorker(self)
        self.hid_worker.node_present.connect(self._on_node_present)
        self.hid_worker.link_up.connect(self._on_link_up)
        self.hid_worker.eq_changed.connect(self._on_live_eq_changed)
        self.hid_worker.lights_changed.connect(self._on_live_lights_changed)
        self.hid_worker.problem.connect(self._on_worker_problem)
        
        # Bluetooth watcher
        self.bt_watcher = BluezWatcher(self.bt_mac, self.bt_adapter, parent=self)
        self.bt_watcher.connected_changed.connect(self._on_bt_changed)
        
        # Status resolver
        self.resolver = StatusResolver(parent=self)
        self.resolver.state_changed.connect(self._on_state_changed)
        
        # Connect hardware -> resolver
        self.hid_worker.node_present.connect(self.resolver.on_node)
        self.hid_worker.link_up.connect(self.resolver.on_link)
        self.bt_watcher.connected_changed.connect(self.resolver.on_bt)
        
        # Start workers
        self.hid_worker.start()
        
        # Battery timer
        self.battery_timer = QTimer(self)
        self.battery_timer.timeout.connect(self.refresh_battery)
        self.battery_timer.start(60000)  # 60 seconds
        
        # Initial battery check
        QTimer.singleShot(1000, self.refresh_battery)
        
        # Firmware version check (once)
        QTimer.singleShot(2000, self._fetch_firmware_version)

    def _apply_startup_state(self):
        if self._start_minimized:
            self.hide()
        else:
            self.show()

    def _load_config(self):
        """Load saved configuration."""
        try:
            with open(self.config_file, "r") as f:
                cfg = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            cfg = {}
            
        # Sidetone settings
        saved_vol = cfg.get("sidetone_vol", 80)
        if saved_vol == 0:
            saved_vol = 80
        self.last_volume = saved_vol
        saved_smart = cfg.get("smart_sidetone", True)
        
        self.st_slider.blockSignals(True)
        self.st_slider.setValue(saved_vol)
        self.st_slider.blockSignals(False)
        
        self.smart_toggle.blockSignals(True)
        self.smart_toggle.setChecked(saved_smart)
        self.smart_toggle.blockSignals(False)
        
        self.on_smart_toggle(saved_smart)
        
        # Lighting settings
        self.light_toggle.blockSignals(True)
        self.light_toggle.setChecked(cfg.get("lights_on", True))
        self.light_toggle.blockSignals(False)
        
        self.color_picker.set_color(cfg.get("color_hex", "#00ff00"))
        
        # EQ mode
        saved_eq = cfg.get("eq_mode", "game")
        modes = ["game", "music", "movie", "custom"]
        if saved_eq in modes:
            idx = modes.index(saved_eq)
            self.eq_group.button(idx).setChecked(True)
        
        # Window settings
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

    def _save_config(self):
        """Save current configuration."""
        cfg = {
            "sidetone_vol": self.last_volume,
            "smart_sidetone": self.smart_toggle.isChecked(),
            "lights_on": self.light_toggle.isChecked(),
            "color_hex": self.color_picker.current_color,
            "eq_mode": self._eq_mode_map.get(self.eq_group.checkedId(), "game"),
        }
        os.makedirs(os.path.dirname(self.config_file), exist_ok=True)
        try:
            with open(self.config_file, "w") as f:
                json.dump(cfg, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save config: {e}")

    def _fetch_firmware_version(self):
        """Fetch and display firmware version."""
        try:
            version = backend.get_firmware_version()
            self.fw_label.setText(f"Firmware: {version}")
        except Exception as e:
            logger.debug(f"Could not fetch firmware: {e}")
            self.fw_label.setText("Firmware: Unavailable")

    # ── State Management ───────────────────────────────────────────────
    @pyqtSlot(object)
    def _on_state_changed(self, state):
        if state == State.WIRELESS:
            self.status_label.setText("Connected · 2.4 GHz")
            self.status_label.setStyleSheet("color: #00ff00;")
            self.link_label.setText("Link: 2.4 GHz Wireless")
            self.link_label.setStyleSheet("color: #00ff00; font-size: 11px;")
            backend.set_default_sink("wireless")
            self.refresh_battery()
        elif state == State.BLUETOOTH:
            self.status_label.setText("Headset · Bluetooth Mode")
            self.status_label.setStyleSheet("color: #00ccff;")
            self.link_label.setText("Link: Bluetooth")
            self.link_label.setStyleSheet("color: #00ccff; font-size: 11px;")
            self.batt_label.setText("--%")
            self.batt_label.setStyleSheet("color: #888888; border-color: #888888;")
            QTimer.singleShot(3000, lambda: backend.set_default_sink("bluetooth"))
        elif state == State.OFF:
            self.status_label.setText("Disconnected · Headset Off")
            self.status_label.setStyleSheet("color: #888888;")
            self.link_label.setText("Link: Disconnected")
            self.link_label.setStyleSheet("color: #888888; font-size: 11px;")
            self.batt_label.setText("--%")
            self.batt_label.setStyleSheet("color: #888888; border-color: #888888;")
        elif state == State.RESOLVING:
            self.status_label.setText("Checking…")
            self.status_label.setStyleSheet("color: #bdc3c7;")
            self.link_label.setText("Link: Resolving…")

    @pyqtSlot(str)
    def _on_live_eq_changed(self, mode):
        modes = ["movie", "music", "custom", "game"]  # workers.py order
        if mode in modes:
            idx = modes.index(mode)
            self.eq_group.button(idx).setChecked(True)

    @pyqtSlot(bool)
    def _on_live_lights_changed(self, is_on):
        self.light_toggle.blockSignals(True)
        self.light_toggle.setChecked(is_on)
        self.light_toggle.blockSignals(False)
        self._save_config()

    @pyqtSlot(bool)
    def _on_node_present(self, present):
        if not present:
            self.fw_label.setText("Firmware: Dongle not found")

    @pyqtSlot(bool)
    def _on_link_up(self, up):
        pass  # Handled by resolver

    @pyqtSlot(bool)
    def _on_bt_changed(self, connected):
        pass  # Handled by resolver

    @pyqtSlot(str)
    def _on_worker_problem(self, msg):
        logger.warning(f"HID worker: {msg}")

    # ── Hardware Sync ──────────────────────────────────────────────────
    def refresh_battery(self):
        if self.resolver.state == State.WIRELESS:
            if self.battery_worker is None or self.battery_worker.isFinished():
                self.battery_worker = BatteryWorker()
                self.battery_worker.result.connect(self._update_battery_ui)
                self.battery_worker.start()

    @pyqtSlot(dict)
    def _update_battery_ui(self, result):
        """Handle detailed battery result from worker."""
        if not isinstance(result, dict):
            # Backward compatibility with old int-only signal
            level = result
            charging = False
        else:
            level = result.get("level", -1)
            charging = result.get("charging", False)
            
        if level < 0:
            self.batt_label.setText("--%")
            self.batt_label.setStyleSheet("color: #888888; border-color: #888888;")
            self.batt_label.setToolTip("Battery: Disconnected")
        else:
            self.batt_label.setText(f"{level}%")
            color = "#ff5555" if level < 20 else "#fce94f" if level < 50 else ACCENT
            self.batt_label.setStyleSheet(f"color: {color}; border-color: {color};")
            tooltip = f"Battery: {level}%"
            if charging:
                tooltip += " ⚡ Charging"
            self.batt_label.setToolTip(tooltip)

    def force_sync(self):
        self._sync_ui_state()
        self.refresh_battery()

    def _sync_ui_state(self):
        try:
            current_eq = backend.get_eq()
            modes = ["movie", "music", "custom", "game"]
            if current_eq in modes:
                idx = modes.index(current_eq)
                self.eq_group.button(idx).setChecked(True)
        except Exception as e:
            logger.debug(f"EQ sync failed: {e}")

    # ── UI Callbacks ───────────────────────────────────────────────────
    def on_eq_changed(self, idx):
        mode = self._eq_mode_map.get(idx, "game")
        backend.set_eq_mode(mode)
        self._save_config()

    def on_sidetone_slider(self, val):
        if not self.smart_toggle.isChecked():
            return
        self.last_volume = val
        self.st_val_label.setText(f"{val}%")
        self.st_val_label.setStyleSheet(f"color: {ACCENT}; font-weight: bold;")
        backend.set_sidetone_volume(val)
        self._save_config()

    def on_smart_toggle(self, checked):
        self.st_slider.setEnabled(checked)
        if checked:
            self.st_status_label.setText("Managed by Smart Sidetone daemon")
            self.st_status_label.setStyleSheet(f"color: {ACCENT}; font-size: 11px;")
            self.st_val_label.setStyleSheet(f"color: {ACCENT}; font-weight: bold;")
            self.st_slider.setValue(self.last_volume)
            self.st_val_label.setText(f"{self.last_volume}%")
            backend.toggle_smart_sidetone(True)
            backend.set_sidetone_volume(self.last_volume)
        else:
            self.st_status_label.setText("Enable Smart Sidetone to adjust volume.")
            self.st_status_label.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
            self.st_val_label.setStyleSheet(f"color: {MUTED}; font-weight: bold;")
            self.st_slider.setValue(self.last_volume)
            self.st_val_label.setText(f"{self.last_volume}% (Muted)")
            backend.toggle_smart_sidetone(False)
            backend.set_sidetone_manual(False)
        self._save_config()

    def on_lights_toggled(self, checked):
        backend.set_lights(checked)
        self._save_config()

    def on_color_changed(self, hexc):
        backend.set_color(hexc)
        self._save_config()

    def open_custom_color_picker(self):
        color = QColorDialog.getColor(QColor(self.color_picker.current_color), self, "Select Chroma Color")
        if color.isValid():
            self.color_picker.set_color(color.name())

    # ── Window Events ──────────────────────────────────────────────────
    def closeEvent(self, e):
        if not self._is_closing and self.tray_icon.isVisible():
            e.ignore()
            self.hide()
            self.tray_icon.showMessage(
                "Barracuda GUI",
                "Application minimized to tray. Right-click tray icon to quit.",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )
            return
        
        self._is_closing = True
        self.settings.setValue("geometry", self.saveGeometry())
        
        if self.hid_worker:
            self.hid_worker.requestInterruption()
            self.hid_worker.wait(2000)
        
        if self.battery_worker and self.battery_worker.isRunning():
            self.battery_worker.wait(1000)
            
        super().closeEvent(e)

    def changeEvent(self, e):
        if e.type() == e.Type.WindowStateChange:
            if self.isMinimized() and self.tray_icon.isVisible():
                e.ignore()
                self.hide()
                return
        super().changeEvent(e)


def main():
    QCoreApplication.setApplicationName("BarracudaGUI")
    QCoreApplication.setApplicationVersion("2.0.0")
    QCoreApplication.setOrganizationName("Godera3")
    
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # Keep running in tray
    app.setStyleSheet(stylesheet(ACCENT))
    
    # Check for existing instance
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, "Error", "System tray not available on this system.")
        sys.exit(1)
    
    w = HeadsetWindow()
    if not w._start_minimized:
        w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()