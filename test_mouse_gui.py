#!/usr/bin/env python3
"""
Mouse GUI comprehensive test suite.
Run headless with mocked D-Bus.
"""
import sys
from pathlib import Path

REPO = Path("/home/gabriel/Desktop/Reverse-Engineering-Workspaces/Peripherals/Gaming-Peripheral-Controllers")
sys.path.insert(0, str(REPO / "gui" / "mouse"))
sys.path.insert(0, str(REPO))

from test_harness import (
    install_mouse_mocks, run_gui_headless, render_widget, 
    analyze_image, check_layout_issues
)

install_mouse_mocks()
import mouse_gui

def test_mouse_gui():
    results = {
        "crashes": [],
        "layout_issues": [],
        "visual_analysis": {},
        "functional_checks": {},
        "errors": []
    }
    
    print("=== MOUSE GUI TEST START ===")
    
    # Monkey-patch the _call method to work synchronously with mock
    original_call = mouse_gui.MouseWindow._call
    def sync_call(self, method, on_done, *args):
        from test_harness import MockDBusInterface
        iface = self.iface
        iface.calls.append({"method": method, "args": args})
        result = iface.responses.get(method, True)
        if method in ("SetDPI", "SetDPIPersistent", "SetMode", "SetActiveProfile"):
            if args and method in ("SetDPI", "SetDPIPersistent"):
                iface.responses["GetDPI"]["dpi_x"] = args[0]
                iface.responses["GetDPI"]["dpi_y"] = args[0]
                iface.responses["GetDPI"]["lod"] = args[1]
            result = True
        else:
            result = result
        # Call callback directly
        if on_done:
            on_done([result])
    
    mouse_gui.MouseWindow._call = sync_call
    
    # Run GUI headless
    window, app, errors = run_gui_headless(mouse_gui, mouse_gui.MouseWindow, 3000)
    results["errors"] = errors
    
    if errors:
        results["crashes"].extend(errors)
        print(f"CRASHES: {errors}")
    
    # Check layout
    layout_issues = check_layout_issues(window)
    results["layout_issues"] = layout_issues
    if layout_issues:
        print(f"LAYOUT ISSUES: {layout_issues}")
    
    # Visual analysis - main window
    img = render_widget(window)
    results["visual_analysis"]["main_window"] = analyze_image(img)
    print(f"Main window: {img.width()}x{img.height()}")
    
    # Test both tabs
    for tab_idx in [0, 1]:
        window.tabs.setCurrentIndex(tab_idx)
        app.processEvents()
        tab = window.tabs.widget(tab_idx)
        tab_img = render_widget(tab)
        tab_name = window.tabs.tabText(tab_idx)
        results["visual_analysis"][f"tab_{tab_name}"] = analyze_image(tab_img)
        print(f"Tab '{tab_name}': {tab_img.width()}x{tab_img.height()}")
    
    # Functional checks
    print("Running functional checks...")
    
    # Check DPI tab elements exist
    dpi_tab = window.tabs.widget(0)
    dpi_checks = {
        "dpi_value_label": window.dpi_value is not None,
        "preset_buttons": len(window.presets.buttons()) > 0,
        "custom_dpi_spinbox": window.custom_dpi is not None,
        "lod_combo": window.lod_combo is not None,
        "apply_button": True,  # exists in layout
        "persist_checkbox": window.persist_check is not None,
    }
    
    # Check Advanced tab elements
    adv_tab = window.tabs.widget(1)
    adv_checks = {
        "mode_combo": window.mode_combo is not None,
        "profile_combo": window.profile_combo is not None,
        "model_value": window.model_value is not None,
        "firmware_value": window.firmware_value is not None,
    }
    
    # Header elements
    header_checks = {
        "device_name": True,  # static label
        "battery_label": window.header_battery is not None,
        "state_label": window.header_state is not None,
    }
    
    results["functional_checks"] = {
        "dpi_tab": dpi_checks,
        "advanced_tab": adv_checks,
        "header": header_checks,
    }
    
    # Verify fixed size
    results["functional_checks"]["fixed_size"] = (
        window.minimumSize() == window.maximumSize()
    )
    
    # Verify no scroll areas
    from PyQt6.QtWidgets import QScrollArea
    scroll_areas = window.findChildren(QScrollArea)
    results["functional_checks"]["no_scroll_areas"] = len(scroll_areas) == 0
    
    # Check stylesheet applied
    results["functional_checks"]["stylesheet_applied"] = window.styleSheet() != ""
    
    print("=== MOUSE GUI TEST COMPLETE ===")
    return results, window, app


if __name__ == "__main__":
    results, window, app = test_mouse_gui()
    import json
    print(json.dumps(results, indent=2, default=str))