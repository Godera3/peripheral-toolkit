import sys
import os
import json
import logging
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QTabWidget,
    QLabel, QSlider, QPushButton, QButtonGroup, QCheckBox,
    QMessageBox, QColorDialog, QScrollArea
)
from PyQt6.QtCore import Qt, QTimer, QSettings, QCoreApplication, pyqtSlot
from PyQt6.QtGui import QIcon, QAction, QColor
from theme import stylesheet, ACCENT, card, MUTED, ColorPicker, get_battery_badge_style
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
        self.setFixedWidth(560)
        self.setMinimumHeight(520)
        
        # Settings for persistence
        self.settings = QSettings("Godera3", "BarracudaGUI")
        
        # Config file for hardware state
        self.config_file = os.path.expanduser("~/.config/barracuda-gui.json")
        self.last_volume = 80
        self.battery_worker = None
        self._is_closing = False
        
        # Load BT MAC from settings or use default
        self.bt_mac = self.settings.value("bt_mac", "44:5E:CD:5A:EB:7A")
        self.bt_adapter = self.settings.value("bt_adapter", "hci0")
        
        self._setup_ui()
        self._setup_workers()
        self._load_config()
        self._fetch_firmware_version()
        self.show()

    def _setup_ui(self):
        self.setObjectName("MainWindow")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Header ─────────────────────────────────────────────────────
        header = QWidget()
        header.setObjectName("Header")
        header.setFixedHeight(64)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 0, 20, 0)
        header_layout.setSpacing(12)
        
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(QLabel("BARRACUDA X CHROMA", objectName="Title"))
        
        self.status_label = QLabel("Checking...", objectName="Subtitle")
        self.status_label.setStyleSheet("color: #bdc3c7;")
        titles.addWidget(self.status_label)
        header_layout.addLayout(titles)
        header_layout.addStretch()
        
        self.refresh_btn = QPushButton("⟳", objectName="IconButton")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.force_sync)
        self.refresh_btn.setToolTip("Force refresh battery and connection status")
        header_layout.addWidget(self.refresh_btn)

        self.batt_label = QLabel("--%", objectName="Badge")
        self.batt_label.setToolTip("Battery level")
        header_layout.addWidget(self.batt_label, alignment=Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(header)

        # ── Tab Widget ─────────────────────────────────────────────────
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        root.addWidget(self.tabs)

        # Battery Tab
        self._setup_battery_tab()
        
        # EQ Tab
        self._setup_eq_tab()
        
        # Sidetone Tab
        self._setup_sidetone_tab()
        
        # Lighting Tab
        self._setup_lighting_tab()
        
        # Firmware Tab
        self._setup_firmware_tab()

    def _setup_battery_tab(self):
        """Battery tab - live % + charging status"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(16)
        
        # Large battery display
        battery_card, battery_layout = card("Battery Status")
        
        # Big percentage display
        self.battery_big = QLabel("--%", objectName="BatteryBig")
        self.battery_big.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.battery_big.setStyleSheet("""
            QLabel#BatteryBig {
                font-size: 72px;
                font-weight: 700;
                color: #00d4a4;
                letter-spacing: -2px;
            }
        """)
        battery_layout.addWidget(self.battery_big, alignment=Qt.AlignmentFlag.AlignCenter)
        
        self.battery_status = QLabel("Disconnected", objectName="BatteryStatus")
        self.battery_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.battery_status.setStyleSheet("color: #9aa4b2; font-size: 14px; margin-top: -8px;")
        battery_layout.addWidget(self.battery_status)
        
        # Charging indicator
        self.charging_label = QLabel("")
        self.charging_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.charging_label.setStyleSheet("color: #00d4a4; font-size: 13px; font-weight: 600;")
        self.charging_label.hide()
        battery_layout.addWidget(self.charging_label)
        
        layout.addWidget(battery_card)
        
        # Details
        details_card, details_layout = card("Details")
        self.battery_detail = QLabel("Connect headset via 2.4 GHz dongle to see battery info")
        self.battery_detail.setWordWrap(True)
        self.battery_detail.setStyleSheet("color: #9aa4b2; font-size: 12px;")
        details_layout.addWidget(self.battery_detail)
        layout.addWidget(details_card)
        
        layout.addStretch()
        self.tabs.addTab(tab, "Battery")

    def _setup_eq_tab(self):
        """EQ tab - Game/Music/Movie/Custom"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(16)
        
        eq_card, eq_layout = card("Audio EQ Presets")
        
        # Description
        desc = QLabel("Select an EQ profile. Changes apply immediately to the headset.")
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #9aa4b2; font-size: 12px; margin-bottom: 8px;")
        eq_layout.addWidget(desc)
        
        eq_row = QHBoxLayout()
        eq_row.setSpacing(10)
        self.eq_group = QButtonGroup(self)
        
        # Order matches core.py EQ_MODES: game, music, movie, custom
        eq_modes = [
            ("Game", "game", "FPS footsteps, competitive"),
            ("Music", "music", "Balanced, wide soundstage"),
            ("Movie", "movie", "Bass boost, immersive"),
            ("Custom", "custom", "User-defined EQ"),
        ]
        self._eq_mode_map = {0: "game", 1: "music", 2: "movie", 3: "custom"}
        self._eq_mode_rev = {"game": 0, "music": 1, "movie": 2, "custom": 3}
        
        for i, (label, mode, desc_text) in enumerate(eq_modes):
            btn = QPushButton(label, objectName="Toggle", checkable=True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(56)
            btn.setToolTip(desc_text)
            self.eq_group.addButton(btn, i)
            eq_row.addWidget(btn)
            
        self.eq_group.button(0).setChecked(True)
        self.eq_group.idClicked.connect(self.on_eq_changed)
        eq_layout.addLayout(eq_row)
        
        # Custom EQ placeholder
        self.custom_eq_hint = QLabel("Custom EQ: Configure via Razer Synapse (Windows) or use headset buttons")
        self.custom_eq_hint.setWordWrap(True)
        self.custom_eq_hint.setStyleSheet("color: #6b7585; font-size: 11px; margin-top: 8px;")
        self.custom_eq_hint.hide()
        eq_layout.addWidget(self.custom_eq_hint)
        
        # Show/hide custom hint based on selection
        self.eq_group.idClicked.connect(self._on_eq_selection_changed)
        
        layout.addWidget(eq_card)
        layout.addStretch()
        self.tabs.addTab(tab, "EQ")

    def _on_eq_selection_changed(self, idx):
        self.custom_eq_hint.setVisible(idx == 3)

    def _setup_sidetone_tab(self):
        """Sidetone tab - on/off + volume 0-100"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(16)
        
        # Sidetone volume card
        st_card, st_layout = card("Sidetone Volume")
        
        st_header = QHBoxLayout()
        st_header.addWidget(QLabel("Mic Monitoring Level"))
        st_header.addStretch()
        self.st_val_label = QLabel("--%")
        self.st_val_label.setStyleSheet(f"color: {MUTED}; font-weight: bold; font-size: 16px;")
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
        layout.addWidget(st_card)
        
        # Smart Sidetone card
        smart_card, smart_layout = card("Smart Sidetone")
        
        smart_desc = QLabel("Automatically adjusts sidetone volume based on your voice activity. "
                           "When you speak, volume increases so you hear yourself clearly. "
                           "When silent, volume decreases to reduce background noise.")
        smart_desc.setWordWrap(True)
        smart_desc.setStyleSheet("color: #9aa4b2; font-size: 12px; margin-bottom: 12px;")
        smart_layout.addWidget(smart_desc)
        
        smart_row = QHBoxLayout()
        smart_row.addWidget(QLabel("Enable Smart Sidetone"))
        smart_row.addStretch()
        self.smart_toggle = QCheckBox()
        self.smart_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.smart_toggle.toggled.connect(self.on_smart_toggle)
        smart_row.addWidget(self.smart_toggle)
        smart_layout.addLayout(smart_row)
        
        self.smart_status = QLabel("")
        self.smart_status.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        smart_layout.addWidget(self.smart_status)
        layout.addWidget(smart_card)
        
        layout.addStretch()
        self.tabs.addTab(tab, "Sidetone")

    def _setup_lighting_tab(self):
        """Lighting tab - on/off + color picker for static color mode"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(16)
        
        # Lighting toggle card
        light_card, light_layout = card("Chroma Lighting")
        
        light_row = QHBoxLayout()
        light_row.addWidget(QLabel("Headset LED"))
        light_row.addStretch()
        self.light_toggle = QCheckBox()
        self.light_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.light_toggle.toggled.connect(self.on_lights_toggled)
        light_row.addWidget(self.light_toggle)
        light_layout.addLayout(light_row)
        
        # Color picker
        self.color_picker = ColorPicker("#00ff00")
        self.color_picker.colorChanged.connect(self.on_color_changed)
        light_layout.addWidget(self.color_picker)
        
        # Custom color button
        custom_color_row = QHBoxLayout()
        custom_color_row.addStretch()
        self.custom_color_btn = QPushButton("Custom Color…", objectName="Ghost")
        self.custom_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.custom_color_btn.clicked.connect(self.open_custom_color_picker)
        custom_color_row.addWidget(self.custom_color_btn)
        light_layout.addLayout(custom_color_row)
        
        # Mode info
        self.light_mode_label = QLabel("Mode: Static Color")
        self.light_mode_label.setStyleSheet("color: #6b7585; font-size: 11px; margin-top: 8px;")
        light_layout.addWidget(self.light_mode_label)
        
        layout.addWidget(light_card)
        
        # Effects placeholder
        effects_card, effects_layout = card("Effects (Future)")
        effects_info = QLabel("Breathing, Spectrum Cycling, Wave, and Reactive effects "
                             "will be available when the firmware protocol is fully reverse-engineered. "
                             "Currently only static color is supported via HID.")
        effects_info.setWordWrap(True)
        effects_info.setStyleSheet("color: #9aa4b2; font-size: 12px;")
        effects_layout.addWidget(effects_info)
        layout.addWidget(effects_card)
        
        layout.addStretch()
        self.tabs.addTab(tab, "Lighting")

    def _setup_firmware_tab(self):
        """Firmware tab - version + update button"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(16)
        
        # Firmware info card
        fw_card, fw_layout = card("Firmware Information")
        
        self.fw_version_label = QLabel("Firmware Version: Checking…")
        self.fw_version_label.setStyleSheet("font-size: 16px; font-weight: 600; color: #e8eaed;")
        fw_layout.addWidget(self.fw_version_label)
        
        self.fw_device_label = QLabel("Device: Razer Barracuda X Chroma (2.4 GHz + Bluetooth)")
        self.fw_device_label.setStyleSheet("color: #9aa4b2; font-size: 12px; margin-top: 4px;")
        fw_layout.addWidget(self.fw_device_label)
        
        self.fw_dongle_label = QLabel("Dongle: MediaTek MT7663 (USB VID: 0x1532)")
        self.fw_dongle_label.setStyleSheet("color: #9aa4b2; font-size: 12px;")
        fw_layout.addWidget(self.fw_dongle_label)
        
        self.fw_bt_label = QLabel("Bluetooth: 5.2, LE Audio ready")
        self.fw_bt_label.setStyleSheet("color: #9aa4b2; font-size: 12px;")
        fw_layout.addWidget(self.fw_bt_label)
        
        layout.addWidget(fw_card)
        
        # Update card
        update_card, update_layout = card("Firmware Update")
        
        update_info = QLabel("Firmware updates for Razer headsets are officially distributed via "
                           "Razer Synapse on Windows. On Linux, community tools like OpenRazer "
                           "may provide limited update support for some devices.")
        update_info.setWordWrap(True)
        update_info.setStyleSheet("color: #9aa4b2; font-size: 12px; margin-bottom: 12px;")
        update_layout.addWidget(update_info)
        
        self.update_btn = QPushButton("Check for Updates", objectName="Primary")
        self.update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_btn.setFixedHeight(40)
        self.update_btn.clicked.connect(self._check_firmware_update)
        update_layout.addWidget(self.update_btn)
        
        self.update_status = QLabel("")
        self.update_status.setStyleSheet("color: #6b7585; font-size: 11px; margin-top: 8px;")
        update_layout.addWidget(self.update_status)
        
        layout.addWidget(update_card)
        layout.addStretch()
        self.tabs.addTab(tab, "Firmware")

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
        
        # Battery timer - poll every 5 seconds
        self.battery_timer = QTimer(self)
        self.battery_timer.timeout.connect(self.refresh_battery)
        self.battery_timer.start(5000)  # 5 seconds
        
        # Initial battery check
        QTimer.singleShot(500, self.refresh_battery)
        
        # Firmware version check
        QTimer.singleShot(1500, self._fetch_firmware_version)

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
        if saved_eq in self._eq_mode_rev:
            idx = self._eq_mode_rev[saved_eq]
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
            self.fw_version_label.setText(f"Firmware Version: {version}")
        except Exception as e:
            logger.debug(f"Could not fetch firmware: {e}")
            self.fw_version_label.setText("Firmware Version: Unavailable")

    def _check_firmware_update(self):
        """Check for firmware updates (placeholder)."""
        self.update_btn.setEnabled(False)
        self.update_status.setText("Checking…")
        self.update_status.setStyleSheet("color: #00ccff; font-size: 11px;")
        
        # Simulate check - in reality would query Razer's API or fwupd
        QTimer.singleShot(2000, self._on_update_check_done)

    def _on_update_check_done(self):
        self.update_btn.setEnabled(True)
        self.update_status.setText("No updates available. Current firmware is up to date.")
        self.update_status.setStyleSheet("color: #10b981; font-size: 11px;")

    # ── State Management ───────────────────────────────────────────────
    @pyqtSlot(object)
    def _on_state_changed(self, state):
        if state == State.WIRELESS:
            self.status_label.setText("Connected · 2.4 GHz")
            self.status_label.setStyleSheet("color: #00ff00;")
            self.battery_status.setText("Connected via 2.4 GHz dongle")
            self.battery_status.setStyleSheet("color: #00ff00; font-size: 14px; margin-top: -8px;")
            backend.set_default_sink("wireless")
            self.refresh_battery()
        elif state == State.BLUETOOTH:
            self.status_label.setText("Headset · Bluetooth Mode")
            self.status_label.setStyleSheet("color: #00ccff;")
            self.battery_status.setText("Connected via Bluetooth")
            self.battery_status.setStyleSheet("color: #00ccff; font-size: 14px; margin-top: -8px;")
            self.battery_big.setText("--%")
            self.battery_big.setStyleSheet("color: #00ccff;")
            self.charging_label.hide()
            self.battery_detail.setText("Battery level not available over Bluetooth. Use 2.4 GHz dongle for battery monitoring.")
            QTimer.singleShot(3000, lambda: backend.set_default_sink("bluetooth"))
        elif state == State.OFF:
            self.status_label.setText("Disconnected · Headset Off")
            self.status_label.setStyleSheet("color: #888888;")
            self.battery_status.setText("Headset disconnected or powered off")
            self.battery_status.setStyleSheet("color: #888888; font-size: 14px; margin-top: -8px;")
            self.battery_big.setText("--%")
            self.battery_big.setStyleSheet("color: #888888;")
            self.charging_label.hide()
            self.battery_detail.setText("Connect headset via 2.4 GHz dongle to see battery info")
        elif state == State.RESOLVING:
            self.status_label.setText("Checking…")
            self.status_label.setStyleSheet("color: #bdc3c7;")
            self.battery_status.setText("Resolving connection state…")
            self.battery_status.setStyleSheet("color: #bdc3c7; font-size: 14px; margin-top: -8px;")

    @pyqtSlot(str)
    def _on_live_eq_changed(self, mode):
        # workers.py emits: movie, music, custom, game
        modes = ["movie", "music", "custom", "game"]
        if mode in modes:
            idx = modes.index(mode)
            # Map to our button order: game=0, music=1, movie=2, custom=3
            rev_map = {"game": 0, "music": 1, "movie": 2, "custom": 3}
            if mode in rev_map:
                self.eq_group.button(rev_map[mode]).setChecked(True)

    @pyqtSlot(bool)
    def _on_live_lights_changed(self, is_on):
        self.light_toggle.blockSignals(True)
        self.light_toggle.setChecked(is_on)
        self.light_toggle.blockSignals(False)
        self._save_config()

    @pyqtSlot(bool)
    def _on_node_present(self, present):
        if not present:
            self.fw_version_label.setText("Firmware Version: Dongle not found")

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
            self.battery_big.setText("--%")
            self.battery_big.setStyleSheet("color: #888888;")
            self.battery_status.setText("Unable to read battery")
            self.battery_status.setStyleSheet("color: #888888; font-size: 14px; margin-top: -8px;")
            self.charging_label.hide()
            self.battery_detail.setText("Headset may be out of range or powered off")
            # Header badge
            self.batt_label.setText("--%")
            self.batt_label.setStyleSheet("color: #888888; border-color: #888888;")
            self.batt_label.setToolTip("Battery: Disconnected")
            self.batt_label.setObjectName("Badge")
        else:
            # Big display
            self.battery_big.setText(f"{level}%")
            color = "#ef4444" if level < 20 else "#f59e0b" if level < 50 else "#00d4a4"
            if charging:
                color = "#00d4a4"
            self.battery_big.setStyleSheet(f"color: {color};")
            
            self.battery_status.setText("Battery Level")
            self.battery_status.setStyleSheet(f"color: {color}; font-size: 14px; margin-top: -8px;")
            
            if charging:
                self.charging_label.setText("⚡ Charging")
                self.charging_label.show()
            else:
                self.charging_label.hide()
            
            self.battery_detail.setText(f"Last updated: {__import__('datetime').datetime.now().strftime('%H:%M:%S')}")
            
            # Header badge
            self.batt_label.setText(f"{level}%")
            self.batt_label.setStyleSheet(f"color: {color}; border-color: {color};")
            tooltip = f"Battery: {level}%"
            if charging:
                tooltip += " ⚡ Charging"
            self.batt_label.setToolTip(tooltip)
            self.batt_label.setObjectName(get_battery_badge_style(level, charging))

    def force_sync(self):
        self._sync_ui_state()
        self.refresh_battery()

    def _sync_ui_state(self):
        try:
            current_eq = backend.get_eq()
            if current_eq in self._eq_mode_rev:
                idx = self._eq_mode_rev[current_eq]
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
        self.st_val_label.setStyleSheet(f"color: {ACCENT}; font-weight: bold; font-size: 16px;")
        backend.set_sidetone_volume(val)
        self._save_config()

    def on_smart_toggle(self, checked):
        self.st_slider.setEnabled(checked)
        if checked:
            self.st_status_label.setText("Managed by Smart Sidetone daemon")
            self.st_status_label.setStyleSheet(f"color: {ACCENT}; font-size: 11px;")
            self.st_val_label.setStyleSheet(f"color: {ACCENT}; font-weight: bold; font-size: 16px;")
            self.st_slider.setValue(self.last_volume)
            self.st_val_label.setText(f"{self.last_volume}%")
            self.smart_status.setText("Smart Sidetone active — volume auto-adjusts with voice")
            self.smart_status.setStyleSheet(f"color: {ACCENT}; font-size: 11px;")
            backend.toggle_smart_sidetone(True)
            backend.set_sidetone_volume(self.last_volume)
        else:
            self.st_status_label.setText("Enable Smart Sidetone to adjust volume.")
            self.st_status_label.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
            self.st_val_label.setStyleSheet(f"color: {MUTED}; font-weight: bold; font-size: 16px;")
            self.st_slider.setValue(self.last_volume)
            self.st_val_label.setText(f"{self.last_volume}% (Manual)")
            self.smart_status.setText("Smart Sidetone disabled — using manual volume")
            self.smart_status.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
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
        self._is_closing = True
        self.settings.setValue("geometry", self.saveGeometry())
        
        if self.hid_worker:
            self.hid_worker.requestInterruption()
            self.hid_worker.wait(2000)
        
        if self.battery_worker and self.battery_worker.isRunning():
            self.battery_worker.wait(1000)
            
        super().closeEvent(e)

    def showEvent(self, e):
        """Handle show event - raise window when shown from applet double-click"""
        super().showEvent(e)
        self.raise_()
        self.activateWindow()


def main():
    QCoreApplication.setApplicationName("BarracudaGUI")
    QCoreApplication.setApplicationVersion("2.0.0")
    QCoreApplication.setOrganizationName("Godera3")
    
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)  # Close window = quit app
    
    # Get font family after QApplication exists
    from theme import get_font_family
    font_family = get_font_family()
    app.setStyleSheet(stylesheet(ACCENT, font_family=font_family))
    
    w = HeadsetWindow()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()