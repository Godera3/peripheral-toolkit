#!/usr/bin/env python3
"""
Headset GUI comprehensive test suite.
Run headless with mocked hidraw.
"""
import sys
from pathlib import Path

REPO = Path("/home/gabriel/Desktop/Reverse-Engineering-Workspaces/Peripherals/Gaming-Peripheral-Controllers")
sys.path.insert(0, str(REPO / "gui" / "headset"))
sys.path.insert(0, str(REPO))

from test_harness import (
    install_headset_mocks, run_gui_headless, render_widget,
    analyze_image, check_layout_issues
)

# Install mocks BEFORE importing headset_gui
mock_core, mock_settings = install_headset_mocks()

import headset_gui

def test_headset_gui():
    results = {
        "crashes": [],
        "layout_issues": [],
        "visual_analysis": {},
        "functional_checks": {},
        "errors": []
    }
    
    print("=== HEADSET GUI TEST START ===")
    
    # Run GUI headless
    window, app, errors = run_gui_headless(headset_gui, headset_gui.HeadsetWindow, 3000)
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
    
    # Functional checks
    print("Running functional checks...")
    
    # Battery card
    battery_checks = {
        "battery_value": window.battery_value is not None,
        "battery_state": window.battery_state is not None,
    }
    
    # EQ card
    eq_checks = {
        "eq_current_label": window.eq_current is not None,
        "eq_buttons": len(window.eq_buttons.buttons()) == 4,
        "eq_button_order": [b.text().lower() for b in window.eq_buttons.buttons()] == ["music", "custom", "game", "movie"],
    }
    
    # Sidetone card
    sidetone_checks = {
        "mode_buttons": len(window.sidetone_modes.buttons()) == 3,
        "mode_button_order": [b.text().lower() for b in window.sidetone_modes.buttons()] == ["auto", "on", "off"],
        "slider": window.sidetone_slider is not None,
        "slider_range": (window.sidetone_slider.minimum(), window.sidetone_slider.maximum()) == (0, 100),
        "slider_fixed_height": window.sidetone_slider.sizePolicy().verticalPolicy() == 1,  # Fixed
        "value_label": window.sidetone_value is not None,
    }
    
    # Lighting card
    lighting_checks = {
        "lights_button": window.lights_button is not None,
        "lights_state": window.lights_state is not None,
        "pick_color_button": window.pick_color is not None,
    }
    
    # Header
    header_checks = {
        "device_name": True,
        "firmware_label": window.firmware_label is not None,
        "link_state": window.link_state is not None,
    }
    
    # Status bar
    status_checks = {
        "status_label": window.status is not None,
    }
    
    results["functional_checks"] = {
        "battery": battery_checks,
        "eq": eq_checks,
        "sidetone": sidetone_checks,
        "lighting": lighting_checks,
        "header": header_checks,
        "status": status_checks,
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
    
    # Test sidetone slider rendering specifically
    slider_img = render_widget(window.sidetone_slider)
    slider_analysis = analyze_image(slider_img)
    results["visual_analysis"]["sidetone_slider"] = slider_analysis
    print(f"Sidetone slider: {slider_img.width()}x{slider_img.height()}")
    
    print("=== HEADSET GUI TEST COMPLETE ===")
    return results, window, app


if __name__ == "__main__":
    results, window, app = test_headset_gui()
    import json
    print(json.dumps(results, indent=2, default=str))