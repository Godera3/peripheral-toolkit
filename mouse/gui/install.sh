#!/usr/bin/env bash
# install-gui.sh — Install Logitech HID++ GUI
set -euo pipefail

INSTALL_DIR="/opt/hidpp-gui"
DESKTOP_DIR="/usr/share/applications"

echo "=== Installing Logitech HID++ GUI ==="

# 1. Create install directory
sudo mkdir -p "$INSTALL_DIR"
sudo cp main_window.py "$INSTALL_DIR/"
sudo chmod 755 "$INSTALL_DIR/main_window.py"

# 2. Create desktop entry
cat << 'EOF' | sudo tee "$DESKTOP_DIR/logitech-hidpp-gui.desktop"
[Desktop Entry]
Name=Logitech HID++ Control
Comment=Configure Logitech mouse DPI, buttons, profiles
Exec=python3 /opt/hidpp-gui/main_window.py
Icon=input-mouse-symbolic
Terminal=false
Type=Application
Categories=Settings;HardwareSettings;
StartupNotify=true
Keywords=mouse;logitech;dpi;gaming;
EOF

# 3. Install Python dependencies (PyQt6, PyQt6-DBus)
pip3 install --user PyQt6 PyQt6-DBus 2>/dev/null || echo "Install PyQt6 system-wide: sudo apt install python3-pyqt6 python3-pyqt6-dbus"

echo "=== GUI installed ==="
echo "Launch from app menu: Logitech HID++ Control"
echo "Or run: python3 /opt/hidpp-gui/main_window.py"