#!/usr/bin/env bash
set -euo pipefail

# Gaming Peripheral Controllers - Install Script
# Installs udev rules, systemd user services, D-Bus services, and desktop entries

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_NAME="${SUDO_USER:-$USER}"
USER_HOME=$(getent passwd "$USER_NAME" | cut -d: -f6)

echo "=== Gaming Peripheral Controllers Install ==="
echo "Source: $SCRIPT_DIR"
echo "User: $USER_NAME"
echo "Home: $USER_HOME"
echo

# 1. Udev rules (requires sudo)
echo "[1/7] Installing udev rules..."
sudo cp "$SCRIPT_DIR/udev/99-razer-barracuda.rules" /etc/udev/rules.d/
sudo cp "$SCRIPT_DIR/udev/99-logitech-mouse.rules" /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger
echo "    Udev rules installed"

# 2. Systemd user services
echo "[2/7] Installing systemd user services..."
mkdir -p "$USER_HOME/.config/systemd/user"
cp "$SCRIPT_DIR/systemd/user/"*.service "$USER_HOME/.config/systemd/user/"
systemctl --user daemon-reload

# Enable services
systemctl --user enable hidpp-daemon.service
systemctl --user enable razer-mute-watcher.service
systemctl --user enable razer-volume-daemon.service
systemctl --user enable razer-sidetone-daemon.service

# Start services
systemctl --user start hidpp-daemon.service
systemctl --user start razer-mute-watcher.service
systemctl --user start razer-volume-daemon.service
systemctl --user start razer-sidetone-daemon.service
echo "    Systemd user services installed and started"

# 3. D-Bus service files
echo "[3/7] Installing D-Bus service files..."
mkdir -p "$USER_HOME/.local/share/dbus-1/services"
cp "$SCRIPT_DIR/dbus/"*.service "$USER_HOME/.local/share/dbus-1/services/"
echo "    D-Bus service files installed"

# 4. Desktop entries
echo "[4/7] Installing desktop entries..."
mkdir -p "$USER_HOME/.local/share/applications"
cp "$SCRIPT_DIR/desktop/"*.desktop "$USER_HOME/.local/share/applications/"
echo "    Desktop entries installed"

# 5. GUI launchers (PyQt6 apps + absolute Exec paths)
echo "[5/7] Installing GUI launchers..."
mkdir -p "$USER_HOME/.local/bin"
for app in logitech-mouse-control razer-headset-control; do
    sed -i "s|^Exec=.*|Exec=$USER_HOME/.local/bin/$app|" "$USER_HOME/.local/share/applications/$app.desktop"
done
cat > "$USER_HOME/.local/bin/logitech-mouse-control" <<EOF
#!/usr/bin/env bash
exec python3 "$SCRIPT_DIR/gui/mouse/mouse_gui.py" "\$@"
EOF
cat > "$USER_HOME/.local/bin/razer-headset-control" <<EOF
#!/usr/bin/env bash
exec python3 "$SCRIPT_DIR/gui/headset/headset_gui.py" "\$@"
EOF
chmod +x "$USER_HOME/.local/bin/logitech-mouse-control" "$USER_HOME/.local/bin/razer-headset-control"
echo "    GUI launchers installed"

# 6. Cinnamon applets (already in ~/.local/share/cinnamon/applets/)
echo "[6/7] Cinnamon applets already installed"

# 7. Verify
echo "[7/7] Verifying installation..."
echo "  - Udev rules:"
ls -la /etc/udev/rules.d/99-*-barracuda.rules /etc/udev/rules.d/99-*-mouse.rules 2>/dev/null || true
echo "  - Systemd services:"
systemctl --user is-enabled hidpp-daemon.service razer-mute-watcher.service razer-volume-daemon.service razer-sidetone-daemon.service 2>/dev/null || true
systemctl --user is-active hidpp-daemon.service razer-mute-watcher.service razer-volume-daemon.service razer-sidetone-daemon.service 2>/dev/null || true
echo "  - D-Bus service:"
ls -la "$USER_HOME/.local/share/dbus-1/services/" 2>/dev/null || true
echo "  - Desktop entries:"
ls -la "$USER_HOME/.local/share/applications/"*razer* "$USER_HOME/.local/share/applications/"*logitech* 2>/dev/null || true
echo "  - GUI launchers:"
ls -la "$USER_HOME/.local/bin/logitech-mouse-control" "$USER_HOME/.local/bin/razer-headset-control" 2>/dev/null || true

echo
echo "=== Installation Complete ==="
echo "Run 'systemctl --user status hidpp-daemon.service' to verify HID++ daemon"
echo "Run 'busctl --user call com.logitech.HIDppDaemon /com/logitech/HIDppDaemon com.logitech.HIDppDaemon GetBattery' to test D-Bus API"
