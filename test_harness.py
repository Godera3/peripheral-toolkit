"""
Headless test harness for both GUIs.
Provides mocked D-Bus (mouse) and mocked hidraw (headset) so GUIs run without hardware.
"""
import sys
import os
from pathlib import Path
from unittest.mock import MagicMock, patch, AsyncMock
from typing import Dict, Any, List, Callable

# Add both GUI paths
REPO = Path("/home/gabriel/Desktop/Reverse-Engineering-Workspaces/Peripherals/Gaming-Peripheral-Controllers")
sys.path.insert(0, str(REPO / "gui" / "mouse"))
sys.path.insert(0, str(REPO / "gui" / "headset"))
sys.path.insert(0, str(REPO / "headset"))

# Mock D-Bus before importing mouse_gui
import mouse_gui as mouse_module

class MockDBusInterface:
    def __init__(self, *args, **kwargs):
        self.calls: List[Dict] = []
        self.responses: Dict[str, Any] = {
            "GetBattery": {"level": 75, "charging": False, "connected": True},
            "GetDPI": {"dpi_x": 1600, "dpi_y": 1600, "lod": 2, "sensor": 1, "default_x": 1600, "default_y": 1600},
            "GetDPIPresets": [400, 800, 1600, 3200, 6400],
            "GetMode": "host",
            "GetProfiles": {"active": 0, "mode": "host"},
            "GetDeviceInfo": {"model_id": 0xC547, "fw_version": "123.001.0001", "name": "G Pro X Superlight 2 SE"},
        }
        self.async_results = {}

    def asyncCall(self, method: str, *args):
        self.calls.append({"method": method, "args": args})
        from PyQt6.QtCore import QObject
        
        class MockPendingCall(QObject):
            def __init__(self, result_data):
                super().__init__()
                self._result = result_data
            
            def waitForFinished(self):
                return True
        
        result = self.responses.get(method, True)
        if method in ("SetDPI", "SetDPIPersistent", "SetMode", "SetActiveProfile"):
            if args and method in ("SetDPI", "SetDPIPersistent"):
                self.responses["GetDPI"]["dpi_x"] = args[0]
                self.responses["GetDPI"]["dpi_y"] = args[0]
                self.responses["GetDPI"]["lod"] = args[1]
            elif method == "SetMode":
                self.responses["GetMode"] = args[0]
            elif method == "SetActiveProfile":
                self.responses["GetProfiles"]["active"] = args[0]
            result_data = [True]
        else:
            result_data = [result]
        
        return MockPendingCall(result_data)

    def isValid(self):
        return True


# Mock headset core before importing headset_gui
import headset.core as headset_core

class MockHeadsetCore:
    def __init__(self):
        self.battery = {"level": 70, "charging": False, "connected": True}
        self.eq = "game"
        self.sidetone_volume = 60
        self.lights_on = False
        self.link_state = 1
        self.firmware = "5.115.0.0"
        self.calls: List[Dict] = []

    def get_battery_detailed(self):
        self.calls.append({"fn": "get_battery_detailed"})
        return self.battery.copy()

    def get_eq(self):
        self.calls.append({"fn": "get_eq"})
        return self.eq

    def set_eq(self, mode):
        self.calls.append({"fn": "set_eq", "mode": mode})
        self.eq = mode
        return True

    def get_sidetone_volume(self):
        self.calls.append({"fn": "get_sidetone_volume"})
        return self.sidetone_volume

    def set_sidetone_volume(self, vol):
        self.calls.append({"fn": "set_sidetone_volume", "vol": vol})
        self.sidetone_volume = vol
        return True

    def set_sidetone(self, on):
        self.calls.append({"fn": "set_sidetone", "on": on})
        return True

    def get_lights_state(self):
        self.calls.append({"fn": "get_lights_state"})
        return self.lights_on

    def set_lights_on(self):
        self.calls.append({"fn": "set_lights_on"})
        self.lights_on = True
        return True

    def set_lights_off(self):
        self.calls.append({"fn": "set_lights_off"})
        self.lights_on = False
        return True

    def set_color(self, r, g, b):
        self.calls.append({"fn": "set_color", "rgb": (r, g, b)})
        return True

    def get_link_state(self):
        self.calls.append({"fn": "get_link_state"})
        return self.link_state

    def get_firmware_version(self):
        self.calls.append({"fn": "get_firmware_version"})
        return self.firmware


# Mock settings
import headset.settings as headset_settings

class MockSettings:
    def __init__(self):
        self.data = {
            "sidetone_volume": 66,
            "sidetone_mode": "auto",
            "lights_on": False,
            "color_hex": "#00ccff",
            "eq_mode": "game",
        }

    def load(self):
        return self.data.copy()

    def raw(self):
        return self.data.copy()

    def save(self, **changes):
        self.data.update(changes)


# Mock systemctl for sidetone daemon
import subprocess
real_run = subprocess.run

def mock_run(cmd, *args, **kwargs):
    if cmd and cmd[0] == "systemctl" and "--user" in cmd:
        mock = MagicMock()
        if "is-active" in cmd:
            mock.stdout = "active\n"
            mock.returncode = 0
        else:
            mock.stdout = ""
            mock.returncode = 0
        return mock
    return real_run(cmd, *args, **kwargs)


def install_mouse_mocks():
    """Patch mouse_gui to use mock D-Bus."""
    mouse_module.QDBusInterface = MockDBusInterface
    mouse_module.DBUS_NAME = "mock"
    mouse_module.DBUS_PATH = "/mock"
    mouse_module.DBUS_INTERFACE = "mock"


def install_headset_mocks():
    """Patch headset_gui to use mock core and settings."""
    mock_core = MockHeadsetCore()
    mock_settings = MockSettings()
    
    import headset_gui as hg
    hg.core = mock_core
    hg.settings = mock_settings
    hg.service_active = lambda: True
    hg.service_set = lambda action: None
    
    # Also patch the imported modules
    sys.modules['headset'].core = mock_core
    sys.modules['headset'].settings = mock_settings
    sys.modules['headset.core'] = mock_core
    sys.modules['headset.settings'] = mock_settings
    
    return mock_core, mock_settings


def run_gui_headless(gui_module, window_class, duration_ms=2000):
    """Run a GUI headless, return (window, app, errors)."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QTimer, QEventLoop
    
    errors = []
    original_hook = sys.excepthook
    
    def catch_exc(exc_type, exc_val, exc_tb):
        errors.append(f"{exc_type.__name__}: {exc_val}")
        original_hook(exc_type, exc_val, exc_tb)
    
    sys.excepthook = catch_exc
    
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(gui_module.STYLESHEET)
    
    window = window_class()
    window.show()
    
    loop = QEventLoop()
    QTimer.singleShot(duration_ms, loop.quit)
    loop.exec()
    
    # Process any pending events
    app.processEvents()
    
    sys.excepthook = original_hook
    return window, app, errors


def render_widget(widget):
    """Render a widget to QImage for visual analysis."""
    from PyQt6.QtGui import QImage
    img = widget.grab().toImage()
    return img


def analyze_image(img) -> Dict[str, Any]:
    """Basic image analysis: dimensions, color distribution, widget detection."""
    w, h = img.width(), img.height()
    # Sample pixels for basic analysis
    colors = {}
    for y in range(0, h, max(1, h // 20)):
        for x in range(0, w, max(1, w // 20)):
            c = img.pixelColor(x, y)
            key = (c.red(), c.green(), c.blue(), c.alpha())
            colors[key] = colors.get(key, 0) + 1
    
    # Find dominant colors
    sorted_colors = sorted(colors.items(), key=lambda x: -x[1])[:10]
    
    return {
        "width": w,
        "height": h,
        "unique_colors": len(colors),
        "dominant_colors": [(f"#{r:02x}{g:02x}{b:02x}", cnt) for (r,g,b,a), cnt in sorted_colors],
        "has_transparency": any(a < 255 for (r,g,b,a) in colors),
    }


def check_layout_issues(window) -> List[str]:
    """Check for common layout issues: overlapping, clipped, zero-size widgets."""
    issues = []
    
    def check_widget(w, path=""):
        new_path = f"{path} -> {w.__class__.__name__}"
        geo = w.geometry()
        if geo.width() <= 0 or geo.height() <= 0:
            issues.append(f"ZERO SIZE: {new_path} = {geo.width()}x{geo.height()}")
        if geo.width() > 2000 or geo.height() > 2000:
            issues.append(f"HUGE WIDGET: {new_path} = {geo.width()}x{geo.height()}")
        
        # Check for clipping
        if w.parent():
            parent_geo = w.parent().geometry()
            if geo.right() > parent_geo.width() or geo.bottom() > parent_geo.height():
                issues.append(f"CLIPPED: {new_path} extends beyond parent")
        
        for child in w.children():
            if hasattr(child, 'geometry'):
                check_widget(child, new_path)
    
    check_widget(window)
    return issues


def check_stylesheet_issues(window) -> List[str]:
    """Check for stylesheet problems: unpolished widgets, missing properties."""
    issues = []
    # This is a placeholder - real stylesheet analysis would need deeper Qt introspection
    return issues


if __name__ == "__main__":
    print("Test harness ready. Import this module to run tests.")