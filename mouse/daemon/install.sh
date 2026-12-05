#!/usr/bin/env bash
# install-hidpp-daemon.sh — Install Logitech HID++ daemon system-wide
set -euo pipefail

DAEMON_DIR="/opt/hidpp-daemon"
SERVICE_DIR="/etc/systemd/system"
DBUS_DIR="/usr/share/dbus-1/system-services"
POLKIT_DIR="/usr/share/polkit-1/actions"

echo "=== Installing Logitech HID++ Daemon ==="

# 1. Create daemon directory
sudo mkdir -p "$DAEMON_DIR"
sudo cp hidpp_daemon.py "$DAEMON_DIR/"
sudo chmod 755 "$DAEMON_DIR/hidpp_daemon.py"

# 2. Install systemd service
sudo cp hidpp-daemon.service "$SERVICE_DIR/"
sudo systemctl daemon-reload
sudo systemctl enable hidpp-daemon.service

# 3. Install D-Bus service
sudo cp org.logitech.HIDPPDaemon.service "$DBUS_DIR/"
# 3b. Install D-Bus policy
sudo cp org.logitech.HIDPPDaemon.conf /etc/dbus-1/system.d/

# 4. Install polkit policy
sudo cp org.logitech.hidpp.policy "$POLKIT_DIR/"

# 5. Create udev rule for hidraw access
cat << 'EOF' | sudo tee /etc/udev/rules.d/99-logitech-hidpp.rules
# Logitech HID++ daemon access - receiver
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c547", MODE="0660", GROUP="plugdev", TAG+="systemd"
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c548", MODE="0660", GROUP="plugdev", TAG+="systemd"
# Logitech HID++ daemon access - mouse device (hidpp device)
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="40a9", MODE="0660", GROUP="plugdev", TAG+="systemd"
EOF

# 6. Add user to plugdev group (for hidraw access)
sudo usermod -aG plugdev "$USER"

# 7. Reload udev
sudo udevadm control --reload-rules
sudo udevadm trigger

# 8. Start daemon
sudo systemctl start hidpp-daemon.service

echo "=== Installation complete ==="
echo ""
echo "Daemon installed to: $DAEMON_DIR"
echo "Service: hidpp-daemon.service (enabled)"
echo "D-Bus: org.logitech.HIDPPDaemon"
echo "Polkit: org.logitech.hidpp.*"
echo ""
echo "Test with:"
echo "  gdbus call --system --dest org.logitech.HIDPPDaemon --object-path /org/logitech/HIDPPDaemon --method org.logitech.HIDPPDaemon.GetDeviceInfo"
echo "  gdbus call --system --dest org.logitech.HIDPPDaemon --object-path /org/logitech/HIDPPDaemon --method org.logitech.HIDPPDaemon.GetBattery"
echo ""
echo "NOTE: Log out/in for plugdev group to take effect"