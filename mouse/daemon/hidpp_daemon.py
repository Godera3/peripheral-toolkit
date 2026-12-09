#!/usr/bin/env python3
"""
hidpp-daemon — System daemon for Logitech HID++ 2.0 devices.
Owns /dev/hidraw*, exposes D-Bus API for GUI clients.
"""
import os
import select
import sys
import time
import threading
import logging
from pathlib import Path

import dbus
import dbus.service
import dbus.mainloop.glib
from gi.repository import GLib

# ─── Constants ─────────────────────────────────────────────────────────────
DBUS_NAME = "com.logitech.HIDppDaemon"
DBUS_PATH = "/com/logitech/HIDppDaemon"
DBUS_INTERFACE = "com.logitech.HIDppDaemon"

DEVICE_INDEX = 1
SW_ID = 1

ONBOARD_MODE = 1
HOST_MODE = 2

# Known feature indices on Logitech receiver (from probe)
FEATURE_IDX = {
    "ROOT": 0,
    "FEATURE_SET": 1,
    "DEVICE_INFO": 2,
    "DEVICE_NAME": 3,
    "WIRELESS_STATUS": 4,
    "CONFIG_CHANGE": 5,
    "UNIFIED_BATTERY": 6,
    "XY_STATS": 7,
    "WHEEL_STATS": 8,
    "EXTENDED_DPI": 9,
    "MODE_STATUS": 10,
    "EXTENDED_REPORT_RATE": 12,
    "ONBOARD_PROFILES": 13,
    "BUTTON_FILTER": 14,
}

# ─── Logging ───────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
log = logging.getLogger("hidpp-daemon")

# ─── HID++ Transport ───────────────────────────────────────────────────────
class HIDPPTransport:
    def __init__(self, device_path: str):
        self.device_path = device_path
        self.fd = None
        self._lock = threading.RLock()

    def open(self):
        with self._lock:
            if self.fd is not None:
                return
            self.fd = os.open(self.device_path, os.O_RDWR | os.O_NONBLOCK)
            log.info(f"Opened {self.device_path}")

    def close(self):
        with self._lock:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None

    def drain(self):
        while True:
            ready, _, _ = select.select([self.fd], [], [], 0)
            if not ready:
                return
            try:
                os.read(self.fd, 64)
            except OSError:
                return

    def request(self, feature_idx: int, function: int, params: tuple = (0, 0, 0), long_report: bool = True, timeout: float = 1.2) -> bytes | None:
        """Send HID++ request, return matching reply."""
        with self._lock:
            if self.fd is None:
                raise RuntimeError("Device not open")

            report = 0x11 if long_report else 0x10
            length = 16 if long_report else 3
            header = bytes([report, DEVICE_INDEX, feature_idx, (function << 4) | SW_ID])
            match_header = bytes([0x11, DEVICE_INDEX, feature_idx, (function << 4) | SW_ID])
            packet = header + bytes(params[:length]) + bytes(length - len(params[:length]))

            for attempt in range(3):
                self.drain()
                os.write(self.fd, packet)
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    ready, _, _ = select.select([self.fd], [], [], 0.15)
                    if not ready:
                        continue
                    try:
                        reply = os.read(self.fd, 64)
                    except OSError:
                        continue
                    if reply[:4] == match_header:
                        return reply
                time.sleep(0.05)
            return None

# ─── Feature Implementations ───────────────────────────────────────────────
class FeatureROOT:
    def __init__(self, transport):
        self.t = transport

    def get_count(self) -> int:
        r = self.t.request(FEATURE_IDX["FEATURE_SET"], 0)
        return r[4] if r else 0

    def get_feature(self, index: int) -> int:
        r = self.t.request(FEATURE_IDX["FEATURE_SET"], 1, (index, 0, 0))
        if r:
            return (r[4] << 8) | r[5]
        return 0

class FeatureDeviceInfo:
    def __init__(self, transport):
        self.t = transport

    def get_info(self) -> dict:
        r = self.t.request(FEATURE_IDX["DEVICE_INFO"], 0)
        if not r:
            return {}
        return {
            "model_id": (r[4] << 8) | r[5],
            "fw_version": f"{r[6]}.{r[7]}.{r[8]}.{r[9]}",
        }

class FeatureDeviceName:
    def __init__(self, transport):
        self.t = transport

    def get_name(self) -> str:
        r = self.t.request(FEATURE_IDX["DEVICE_NAME"], 0)
        if not r:
            return ""
        name_bytes = r[4:16]
        return bytes(name_bytes).decode("utf-8", errors="ignore").rstrip("\x00")

class FeatureUnifiedBattery:
    def __init__(self, transport):
        self.t = transport

    def get_level(self) -> dict:
        r = self.t.request(FEATURE_IDX["UNIFIED_BATTERY"], 1, (0, 0, 0), long_report=False)
        if not r:
            return {"level": -1, "charging": False, "connected": False}

        # Response format: [report_id, dev_idx, feat_idx, fn+sw, LEVEL, STATUS, ...]
        level = r[4]        # Byte 4 = battery percentage (0-100)
        status = r[5]       # Byte 5 = status flags

        charging = bool(status & 0x01)
        connected = level >= 0 and level <= 100

        if not connected:
            level = -1

        return {"level": level, "charging": charging, "connected": connected}

class FeatureExtendedDPI:
    def __init__(self, transport):
        self.t = transport

    def get_current(self) -> dict:
        r = self.t.request(FEATURE_IDX["EXTENDED_DPI"], 5, (0, 0, 0))
        if r and len(r) >= 14:
            return {
                "sensor": r[4],
                "dpi_x": (r[5] << 8) | r[6],
                "dpi_y": (r[7] << 8) | r[8],
                "default_x": (r[9] << 8) | r[10],
                "default_y": (r[11] << 8) | r[12],
                "lod": r[13],
            }
        r = self.t.request(FEATURE_IDX["EXTENDED_DPI"], 5, (0, 0, 0), long_report=True)
        if r and len(r) >= 14:
            return {
                "sensor": r[4],
                "dpi_x": (r[5] << 8) | r[6],
                "dpi_y": (r[7] << 8) | r[8],
                "default_x": (r[9] << 8) | r[10],
                "default_y": (r[11] << 8) | r[12],
                "lod": r[13],
            }
        return {"sensor": 0, "dpi_x": 0, "dpi_y": 0, "default_x": 0, "default_y": 0, "lod": 0}

    def read_presets(self) -> list:
        r = self.t.request(FEATURE_IDX["EXTENDED_DPI"], 3, (0, 0, 0))
        if not r:
            return [400, 800, 1200, 1600, 2400, 3200]
        presets = []
        data = r[4:]
        for i in range(0, min(len(data), 12), 2):
            if i + 1 < len(data):
                dpi = (data[i] << 8) | data[i + 1]
                if 100 <= dpi <= 25600:
                    presets.append(dpi)
        return presets if presets else [400, 800, 1200, 1600, 2400, 3200]

    def set_dpi(self, dpi: int, lod: int = 2) -> bool:
        high, low = (dpi >> 8) & 0xFF, dpi & 0xFF
        r = self.t.request(FEATURE_IDX["EXTENDED_DPI"], 6, (0, high, low, high, low, lod))
        return r is not None

class FeatureModeStatus:
    def __init__(self, transport):
        self.t = transport

    def get_mode(self) -> int:
        r = self.t.request(FEATURE_IDX["MODE_STATUS"], 0)
        if r:
            return r[4]
        return 0

class FeatureOnboardProfiles:
    def __init__(self, transport):
        self.t = transport

    def get_mode(self) -> int:
        r = self.t.request(FEATURE_IDX["ONBOARD_PROFILES"], 2)
        if r:
            return r[4]
        return 0

    def set_mode(self, mode: int) -> bool:
        r = self.t.request(FEATURE_IDX["ONBOARD_PROFILES"], 1, (mode, 0, 0))
        return r is not None

    def get_active_profile(self) -> int:
        r = self.t.request(FEATURE_IDX["ONBOARD_PROFILES"], 4)
        if r:
            return r[4]
        return 0

    def set_active_profile(self, profile: int) -> bool:
        r = self.t.request(FEATURE_IDX["ONBOARD_PROFILES"], 5, (profile, 0, 0))
        return r is not None

class FeatureButtonFilter:
    def __init__(self, transport):
        self.t = transport

    def get_button_count(self) -> int:
        r = self.t.request(FEATURE_IDX["BUTTON_FILTER"], 0)
        if r:
            return r[4]
        return 0

    def get_map(self) -> list:
        r = self.t.request(FEATURE_IDX["BUTTON_FILTER"], 3)
        if not r:
            return [1, 2, 3, 4, 5]
        count = r[4]
        if count > 0 and len(r) >= 5 + count:
            return list(r[5:5+count])
        return [1, 2, 3, 4, 5]

    def set_map(self, button_map: list) -> bool:
        payload = bytes([len(button_map)] + button_map)
        r = self.t.request(FEATURE_IDX["BUTTON_FILTER"], 4, tuple(payload))
        return r is not None

# ─── Daemon Core ───────────────────────────────────────────────────────────
class HIDPPDaemon:
    def __init__(self, hidraw_path: str):
        self.transport = HIDPPTransport(hidraw_path)
        self._connected = False
        self._device_name = ""

        # Features (initialized in connect)
        self.root = None
        self.device_info = None
        self.device_name = None
        self.battery = None
        self.dpi = None
        self.mode_status = None
        self.profiles = None
        self.buttons = None

    def connect(self) -> bool:
        try:
            self.transport.open()
            # Initialize features
            self.root = FeatureROOT(self.transport)
            self.device_info = FeatureDeviceInfo(self.transport)
            self.device_name = FeatureDeviceName(self.transport)
            self.battery = FeatureUnifiedBattery(self.transport)
            self.dpi = FeatureExtendedDPI(self.transport)
            self.mode_status = FeatureModeStatus(self.transport)
            self.profiles = FeatureOnboardProfiles(self.transport)
            self.buttons = FeatureButtonFilter(self.transport)

            self._device_name = self.device_name.get_name() or "Logitech Mouse"
            self._connected = True
            log.info(f"Connected to {self._device_name}")
            return True
        except Exception as e:
            log.error(f"Connect failed: {e}")
            return False

    def disconnect(self):
        self.transport.close()
        self._connected = False

    def get_battery(self) -> dict:
        return self.battery.get_level()

    def get_dpi(self) -> dict:
        return self.dpi.get_current()

    def get_dpi_presets(self) -> list:
        return self.dpi.read_presets()

    def set_dpi(self, dpi: int, lod: int = 2) -> bool:
        original_mode = self.profiles.get_mode()
        if original_mode == 1:  # ONBOARD_MODE
            if not self.set_host_mode():
                log.error("Failed to enter host mode")
                return False

        ok = self.set_dpi_raw(dpi, lod)

        # Restore original mode
        if original_mode != self.profiles.get_mode():
            if original_mode == 1:
                self.set_onboard_mode()
            elif original_mode == 2:
                self.set_host_mode()

        return ok

    def set_dpi_raw(self, dpi: int, lod: int) -> bool:
        # Direct DPI set without mode switching (for use when already in host mode)
        return self.dpi.set_dpi(dpi, lod)

    def set_host_mode(self) -> bool:
        return self.profiles.set_mode(2)  # HOST_MODE

    def set_onboard_mode(self) -> bool:
        return self.profiles.set_mode(1)  # ONBOARD_MODE

    def get_mode(self) -> str:
        m = self.profiles.get_mode()
        return "onboard" if m == 1 else "host" if m == 2 else "unknown"

    def set_mode(self, mode: str) -> bool:
        m = 2 if mode == "host" else 1 if mode == "onboard" else None
        if m is None:
            return False
        return self.profiles.set_mode(m)

    def get_profiles(self) -> dict:
        return {
            "active": self.profiles.get_active_profile(),
            "mode": self.get_mode(),
        }

    def set_active_profile(self, profile: int) -> bool:
        return self.profiles.set_active_profile(profile)

    def get_buttons(self) -> dict:
        return {
            "count": self.buttons.get_button_count(),
            "map": self.buttons.get_map(),
        }

    def set_button_map(self, button_map: list) -> bool:
        return self.buttons.set_map(button_map)

    def get_device_info(self) -> dict:
        return {
            "name": self._device_name,
            **self.device_info.get_info(),
        }

# ─── D-Bus Service ─────────────────────────────────────────────────────────
class HIDPPDBusService(dbus.service.Object):
    def __init__(self, daemon):
        self.daemon = daemon
        bus = dbus.SessionBus()
        bus.request_name(DBUS_NAME, dbus.bus.NAME_FLAG_DO_NOT_QUEUE)
        dbus.service.Object.__init__(self, bus, DBUS_PATH)

    @dbus.service.method(DBUS_INTERFACE, in_signature='', out_signature='a{sv}')
    def GetBattery(self):
        return self.daemon.get_battery()

    @dbus.service.method(DBUS_INTERFACE, in_signature='', out_signature='a{sv}')
    def GetDPI(self):
        return self.daemon.dpi.get_current()

    @dbus.service.method(DBUS_INTERFACE, in_signature='', out_signature='ai')
    def GetDPIPresets(self):
        return self.daemon.dpi.read_presets()

    @dbus.service.method(DBUS_INTERFACE, in_signature='ii', out_signature='b')
    def SetDPI(self, dpi: int, lod: int):
        return self.daemon.set_dpi(dpi, lod)

    @dbus.service.method(DBUS_INTERFACE, in_signature='', out_signature='s')
    def GetMode(self):
        return self.daemon.get_mode()

    @dbus.service.method(DBUS_INTERFACE, in_signature='s', out_signature='b')
    def SetMode(self, mode: str):
        return self.daemon.set_mode(mode)

    @dbus.service.method(DBUS_INTERFACE, in_signature='', out_signature='a{sv}')
    def GetProfiles(self):
        return self.daemon.get_profiles()

    @dbus.service.method(DBUS_INTERFACE, in_signature='i', out_signature='b')
    def SetActiveProfile(self, profile: int):
        return self.daemon.set_active_profile(profile)

    @dbus.service.method(DBUS_INTERFACE, in_signature='', out_signature='a{sv}')
    def GetButtons(self):
        return self.daemon.get_buttons()

    @dbus.service.method(DBUS_INTERFACE, in_signature='ai', out_signature='b')
    def SetButtonMap(self, button_map: list):
        return self.daemon.buttons.set_map(button_map)

    @dbus.service.method(DBUS_INTERFACE, in_signature='', out_signature='a{sv}')
    def GetDeviceInfo(self):
        return self.daemon.get_device_info()

    @dbus.service.method(DBUS_INTERFACE, in_signature='ii', out_signature='b')
    def SetDPIPersistent(self, dpi: int, lod: int):
        """Set DPI and keep mouse in host mode for persistence."""
        self.daemon.set_host_mode()
        return self.daemon.set_dpi_raw(dpi, lod)

    @dbus.service.signal(DBUS_INTERFACE, signature='a{sv}')
    def BatteryChanged(self, data):
        pass

    @dbus.service.signal(DBUS_INTERFACE, signature='a{sv}')
    def DPIChanged(self, data):
        pass

    @dbus.service.signal(DBUS_INTERFACE, signature='s')
    def ModeChanged(self, mode):
        pass

# ─── Main ──────────────────────────────────────────────────────────────────
def find_hidraw() -> str:
    for path in Path("/sys/class/hidraw").glob("hidraw*"):
        uevent = path / "device" / "uevent"
        if uevent.exists():
            content = uevent.read_text().lower()
            # HID_ID format: 0003:0000046D:000040A9 -> contains 046d and 40a9
            if "046d" in content and ("40a9" in content or "c547" in content or "c548" in content):
                return f"/dev/{path.name}"
    return "/dev/hidraw4"

def main():
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)

    hidraw = find_hidraw()
    log.info(f"Using HIDRAW: {hidraw}")

    daemon = HIDPPDaemon(hidraw)
    if not daemon.connect():
        log.error("Failed to connect to device")
        sys.exit(1)

    # Start in host mode for persistent DPI
    daemon.set_host_mode()
    log.info(f"Daemon mode: {daemon.get_mode()}")

    service = HIDPPDBusService(daemon)

    def broadcast_battery():
        try:
            data = daemon.get_battery()
            service.BatteryChanged(data)
        except Exception as e:
            log.error(f"Battery broadcast failed: {e}")
        return True

    GLib.timeout_add_seconds(30, broadcast_battery)

    log.info("HIDPP Daemon running on session bus")
    loop = GLib.MainLoop()
    try:
        loop.run()
    except KeyboardInterrupt:
        pass
    finally:
        daemon.transport.close()

if __name__ == "__main__":
    main()