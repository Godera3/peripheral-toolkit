const Applet = imports.ui.applet;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Mainloop = imports.mainloop;
const PopupMenu = imports.ui.popupMenu;
const Settings = imports.ui.settings;
const Util = imports.misc.util;
const Notify = imports.gi.Notify;

const UUID = "logitech-battery@Godera3";

function LogitechBatteryApplet(orientation, panel_height, instance_id) {
    this._init(orientation, panel_height, instance_id);
}

LogitechBatteryApplet.prototype = {
    __proto__: Applet.TextIconApplet.prototype,

    _init: function(orientation, panel_height, instance_id) {
        Applet.TextIconApplet.prototype._init.call(this, orientation, panel_height, instance_id);

        this.instanceId = instance_id;
        this.settings = new Settings.AppletSettings(this, UUID, instance_id);
        this.settings.bindProperty(Settings.BindingDirection.IN, "poll-interval", "pollInterval", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "low-threshold", "lowThreshold", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "critical-threshold", "criticalThreshold", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "show-percentage", "showPercentage", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "show-charging", "showCharging", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "device-path", "devicePath", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "enable-notifications", "enableNotifications", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "notification-thresholds", "notificationThresholds", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "control-panel-command", "controlPanelCommand", this._onSettingsChanged, null);

        this._lastBatteryLevel = -1;
        this._lastCharging = false;
        this._notificationSent = new Set();
        this._batteryBasePath = null;
        this._deviceName = _("Logitech Mouse");
        this._deviceModel = "";

        this.menuManager = new PopupMenu.PopupMenuManager(this);
        this.menu = new Applet.AppletPopupMenu(this, orientation);
        this.menuManager.addMenu(this.menu);

        this._buildMenu();
        this._updateIconAndLabel("--%", false, false);
        this.set_applet_tooltip(_("Logitech Mouse\nDisconnected"));

        this._updateBattery();
    },

    _buildMenu: function() {
        this.menu.removeAll();

        this._deviceLabel = new PopupMenu.PopupMenuItem(this._deviceName, { reactive: false });
        this._deviceLabel.label.set_style("font-weight: bold; font-size: 1.1em;");
        this.menu.addMenuItem(this._deviceLabel);

        if (this._deviceModel) {
            this._modelLabel = new PopupMenu.PopupMenuItem(this._deviceModel, { reactive: false });
            this._modelLabel.label.set_style("font-size: 0.9em; color: #aaa;");
            this.menu.addMenuItem(this._modelLabel);
        }

        this._batteryLabel = new PopupMenu.PopupMenuItem(_("Battery: --%"), { reactive: false });
        this.menu.addMenuItem(this._batteryLabel);

        this._statusLabel = new PopupMenu.PopupMenuItem(_("Status: Unknown"), { reactive: false });
        this.menu.addMenuItem(this._statusLabel);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._refreshItem = new PopupMenu.PopupMenuItem(_("Refresh Now"));
        this._refreshItem.connect('activate', () => this._updateBattery());
        this.menu.addMenuItem(this._refreshItem);

        this._guiItem = new PopupMenu.PopupMenuItem(_("HID++ Tools (Coming Soon)"));
        this._guiItem.connect('activate', () => this._launchControlPanel());
        this.menu.addMenuItem(this._guiItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._settingsItem = new PopupMenu.PopupMenuItem(_("Settings"));
        this._settingsItem.connect('activate', () => this._openSettings());
        this.menu.addMenuItem(this._settingsItem);
    },

    _onSettingsChanged: function() {
        if (this._timeout) {
            Mainloop.source_remove(this._timeout);
        }
        this._batteryBasePath = null;
        this._updateBattery();
    },

    _launchControlPanel: function() {
        this._launchGUI();
    },

    _openSettings: function() {
        try {
            Util.spawnCommandLine("cinnamon-settings applets " + UUID);
        } catch (e) {
            global.logError("Logitech Battery: Failed to open settings: " + e);
        }
    },

    _findBatteryPath: function(filename) {
        if (this._batteryBasePath) {
            let path = this._batteryBasePath + "/" + filename;
            let file = Gio.file_new_for_path(path);
            if (file.query_exists(null)) {
                return path;
            }
        }

        let sysfs = Gio.file_new_for_path("/sys/class/power_supply/");
        let enumerator = null;
        try {
            enumerator = sysfs.enumerate_children("standard::name", Gio.FileQueryInfoFlags.NONE, null);
        } catch (e) {
            global.logError("Logitech Battery: Failed to enumerate power_supply: " + e);
            return null;
        }

        if (!enumerator) {
            return null;
        }

        let info;
        while ((info = enumerator.next_file(null)) !== null) {
            let name = info.get_name();
            if (name.indexOf("hidpp_battery_") === 0) {
                if (this.devicePath && this.devicePath.trim() !== "") {
                    if (name !== this.devicePath.replace("/sys/class/power_supply/", "")) {
                        continue;
                    }
                }

                let deviceNamePath = "/sys/class/power_supply/" + name + "/device_name";
                let deviceNameFile = Gio.file_new_for_path(deviceNamePath);
                try {
                    let [ok, contents] = deviceNameFile.load_contents(null);
                    if (ok) {
                        let deviceName = contents.toString().trim();
                        this._deviceName = deviceName || _("Logitech Mouse");
                        this._rebuildMenu();
                    }
                } catch (e) {
                    // device_name file may not exist on all systems
                }

                let modelPath = "/sys/class/power_supply/" + name + "/model_name";
                let modelFile = Gio.file_new_for_path(modelPath);
                try {
                    let [mOk, mContents] = modelFile.load_contents(null);
                    if (mOk) {
                        this._deviceModel = mContents.toString().trim();
                        this._rebuildMenu();
                    }
                } catch (e) {
                    // model_name file may not exist on all systems
                }

                this._batteryBasePath = "/sys/class/power_supply/" + name;
                return this._batteryBasePath + "/" + filename;
            }
        }
        return null;
    },

    _rebuildMenu: function() {
        if (this._deviceLabel) {
            this._deviceLabel.label.set_text(this._deviceName);
        }
        if (this._modelLabel) {
            this._modelLabel.label.set_text(this._deviceModel);
        } else if (this._deviceModel) {
            this._modelLabel = new PopupMenu.PopupMenuItem(this._deviceModel, { reactive: false });
            this._modelLabel.label.set_style("font-size: 0.9em; color: #aaa;");
            this.menu.addMenuItem(this._modelLabel, 1);
        }
    },

    _updateBattery: function() {
        if (this._timeout) {
            Mainloop.source_remove(this._timeout);
            this._timeout = null;
        }

        try {
            let cap_path = this._findBatteryPath("capacity");
            let status_path = this._findBatteryPath("status");

            if (!cap_path || !status_path) {
                this._setDisconnectedState(_("Mouse not detected"));
                return;
            }

            let status_file = Gio.file_new_for_path(status_path);
            let [sOk, sContents] = status_file.load_contents(null);
            if (!sOk) {
                this._setDisconnectedState(_("Cannot read status"));
                return;
            }
            let status = sContents.toString().trim();

            let isUnknown = (status === "Unknown" || status === "");
            let isCharging = (status === "Charging");
            let isFull = (status === "Full");
            let isDischarging = (status === "Discharging");

            if (isUnknown) {
                this._setDisconnectedState(_("Mouse turned off"));
                return;
            }

            let file = Gio.file_new_for_path(cap_path);
            let [ok, contents] = file.load_contents(null);
            if (!ok) {
                this._setDisconnectedState(_("Cannot read capacity"));
                return;
            }

            let level = parseInt(contents.toString().trim());
            if (isNaN(level)) {
                this._setDisconnectedState(_("Invalid data"));
                return;
            }

            level = Math.max(0, Math.min(100, level));

            this._updateIconAndLabel(level + "%", isCharging, true);
            this._batteryLabel.label.set_text(_("Battery: ") + level + "%");

            let statusText = _("Status: ");
            if (isCharging) {
                statusText += _("Charging") + " ⚡";
            } else if (isFull) {
                statusText += _("Full");
            } else if (isDischarging) {
                statusText += _("Discharging");
            } else {
                statusText += status;
            }
            this._statusLabel.label.set_text(statusText);

            this._checkNotifications(level, isCharging);

        } catch (e) {
            global.logError("Logitech Battery: " + e.message);
            this._setDisconnectedState(_("Error reading battery"));
        }

        this._timeout = Mainloop.timeout_add_seconds(this.pollInterval, this._updateBattery.bind(this));
    },

    _updateIconAndLabel: function(text, charging, connected) {
        if (!this.showPercentage) {
            text = "";
        }
        this.set_applet_label(text);

        let tooltip = this._deviceName + "\nBattery: " + text.replace("%", "") + "%";
        if (charging) {
            tooltip += " ⚡";
        }
        this.set_applet_tooltip(tooltip);

        // Always keep mouse icon, only change label color based on battery state
        this.set_applet_icon_symbolic_name("input-mouse-symbolic");

        let level = parseInt(text.replace("%", "")) || 0;
        let labelActor = this._applet_label;

        if (!connected) {
            if (labelActor) {
                labelActor.set_style("color: #888888;");
            }
        } else if (charging && this.showCharging) {
            if (labelActor) {
                labelActor.set_style("color: #8ae234; font-weight: bold;");
            }
        } else if (level < this.criticalThreshold) {
            if (labelActor) {
                labelActor.set_style("color: #ff5555; font-weight: bold;");
            }
        } else if (level < this.lowThreshold) {
            if (labelActor) {
                labelActor.set_style("color: #fce94f; font-weight: bold;");
            }
        } else if (level < 80) {
            if (labelActor) {
                labelActor.set_style("color: #8ae234;");
            }
        } else {
            if (labelActor) {
                labelActor.set_style("color: #8ae234;");
            }
        }
    },

    _setDisconnectedState: function(reason) {
        this._updateIconAndLabel("--%", false, false);
        this._batteryLabel.label.set_text(_("Battery: ") + reason);
        this._statusLabel.label.set_text(_("Status: Disconnected"));
        this.set_applet_tooltip(this._deviceName + "\n" + reason);
    },

    _checkNotifications: function(level, charging) {
        if (!this.enableNotifications || !Notify.is_initted()) {
            return;
        }

        if (charging && this._lastCharging === false) {
            this._showNotification(
                _("Logitech Mouse Charging"),
                _("Battery is now charging (%d%%)").format(level),
                "battery-full-charging-symbolic"
            );
        }

        for (let i = 0; i < this.notificationThresholds.length; i++) {
            let threshold = parseInt(this.notificationThresholds[i]);
            if (isNaN(threshold)) continue;

            let key = "threshold_" + threshold;
            if (level <= threshold && this._lastBatteryLevel > threshold && !charging && !this._notificationSent.has(key)) {
                this._showNotification(
                    _("Logitech Mouse Battery Low"),
                    _("Battery at %d%%").format(level),
                    "battery-caution-symbolic"
                );
                this._notificationSent.add(key);
            } else if (level > threshold) {
                this._notificationSent.delete(key);
            }
        }
        this._lastBatteryLevel = level;
        this._lastCharging = charging;
    },

    _showNotification: function(summary, body, icon) {
        try {
            let notification = Notify.Notification.new(summary, body, icon);
            notification.show();
        } catch (e) {
            global.logError("Logitech Battery: Notification failed: " + e);
        }
    },

    on_applet_clicked: function(event) {
        // Single click: toggle menu
        if (event.get_click_count() == 1) {
            this.menu.toggle();
        }
        // Double click: open GUI
        else if (event.get_click_count() == 2) {
            this._launchGUI();
        }
    },

    _launchGUI: function() {
        try {
            Util.spawnCommandLine("python3 /opt/hidpp-gui/main_window.py");
        } catch (e) {
            global.logError("Logitech Battery: Failed to launch GUI: " + e);
        }
    },

    on_applet_removed_from_panel: function() {
        this._cleanup();
    },

    destroy: function() {
        this._cleanup();
        Applet.TextIconApplet.prototype.destroy.call(this);
    },

    _cleanup: function() {
        if (this._timeout) {
            Mainloop.source_remove(this._timeout);
            this._timeout = null;
        }
        if (this.menuManager) {
            this.menuManager.destroy();
            this.menuManager = null;
        }
        this.menu = null;
    }
};

function main(metadata, orientation, panel_height, instance_id) {
    GLib.setenv("GSETTINGS_SCHEMA_DIR", GLib.get_home_dir() + "/.local/share/glib-2.0/schemas", true);
    if (!Notify.is_initted()) {
        Notify.init("Logitech Battery Applet");
    }
    return new LogitechBatteryApplet(orientation, panel_height, instance_id);
}