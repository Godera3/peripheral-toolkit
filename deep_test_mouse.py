#!/usr/bin/env python3
"""
Deep functional test for Mouse GUI - run directly without subagents.
"""
import sys
from pathlib import Path

REPO = Path("/home/gabriel/Desktop/Reverse-Engineering-Workspaces/Peripherals/Gaming-Peripheral-Controllers")
sys.path.insert(0, str(REPO / "gui" / "mouse"))
sys.path.insert(0, str(REPO))

from test_harness import install_mouse_mocks, run_gui_headless, render_widget, analyze_image, check_layout_issues

install_mouse_mocks()
import mouse_gui

bugs = []

def add_bug(bug_id, severity, category, desc, repro, expected, actual, file_loc):
    bugs.append({
        "bug_id": bug_id,
        "severity": severity,
        "category": category,
        "description": desc,
        "reproduction_steps": repro,
        "expected_behavior": expected,
        "actual_behavior": actual,
        "file_location": file_loc
    })

print("=== DEEP TEST: MOUSE GUI ===")

# Monkey-patch _call for synchronous mock operation
original_call = mouse_gui.MouseWindow._call
def sync_call(self, method, on_done, *args):
    iface = self.iface
    iface.calls.append({"method": method, "args": args})
    result = iface.responses.get(method, True)
    if method in ("SetDPI", "SetDPIPersistent", "SetMode", "SetActiveProfile"):
        if args and method in ("SetDPI", "SetDPIPersistent"):
            iface.responses["GetDPI"]["dpi_x"] = args[0]
            iface.responses["GetDPI"]["dpi_y"] = args[0]
            iface.responses["GetDPI"]["lod"] = args[1]
        elif method == "SetMode":
            iface.responses["GetMode"] = args[0]
        elif method == "SetActiveProfile":
            iface.responses["GetProfiles"]["active"] = args[0]
        result = True
    if on_done:
        on_done([result])

mouse_gui.MouseWindow._call = sync_call

window, app, errors = run_gui_headless(mouse_gui, mouse_gui.MouseWindow, 2000)

if errors:
    for e in errors:
        add_bug("MOUSE-CRASH-001", "critical", "functional", "Unhandled exception during init", 
                "Launch GUI", "Clean startup", e, "mouse_gui.py")

# TEST 1: Fixed size
if window.minimumSize() != window.maximumSize():
    add_bug("MOUSE-LAYOUT-001", "high", "layout", "Window not fixed size",
            "Check window.sizePolicy()", "Fixed 640x620", f"Min={window.minimumSize()}, Max={window.maximumSize()}", 
            "mouse_gui.py:__init__")

# TEST 2: No scroll areas
from PyQt6.QtWidgets import QScrollArea
scroll_areas = window.findChildren(QScrollArea)
if scroll_areas:
    add_bug("MOUSE-LAYOUT-002", "high", "layout", "Scroll areas present",
            "Find QScrollArea children", "Zero scroll areas", f"Found {len(scroll_areas)} scroll areas",
            "mouse_gui.py")

# TEST 3: DPI Tab - Preset buttons click
print("Testing DPI preset buttons...")
window.tabs.setCurrentIndex(0)
app.processEvents()

initial_dpi = window._dpi_x
for btn in window.presets.buttons():
    dpi_val = window.presets.id(btn)
    btn.click()
    app.processEvents()
    if window._dpi_x != dpi_val:
        add_bug(f"MOUSE-FUNC-00{dpi_val}", "high", "functional", f"Preset button {dpi_val} doesn't update DPI",
                f"Click preset {dpi_val} button", f"DPI updates to {dpi_val}", f"DPI stuck at {window._dpi_x}",
                "mouse_gui.py:_write_dpi")

# TEST 4: Custom DPI spinbox + LOD + Apply
print("Testing custom DPI...")
window.custom_dpi.setValue(3200)
window.lod_combo.setCurrentIndex(2)  # LOD 3
window.custom_dpi.setValue(3200)
# Find apply button in layout
apply_btn = None
for child in window.tabs.widget(0).findChildren(type(window.custom_dpi).__bases__[0]):
    pass
# Just call directly
mouse_gui.MouseWindow._write_dpi(window, 3200)
app.processEvents()
if window._dpi_x != 3200:
    add_bug("MOUSE-FUNC-004", "high", "functional", "Custom DPI apply doesn't work",
            "Set custom DPI to 3200, LOD 3, click Apply", "DPI becomes 3200", f"DPI is {window._dpi_x}",
            "mouse_gui.py:_apply_custom")

# TEST 5: Persist checkbox
window.persist_check.setChecked(True)
app.processEvents()
if not window.persist_check.isChecked():
    add_bug("MOUSE-FUNC-005", "medium", "functional", "Persist checkbox doesn't stay checked",
            "Check persist checkbox", "Checkbox checked", "Checkbox unchecked",
            "mouse_gui.py")

# TEST 6: Mode combo
print("Testing mode combo...")
window.tabs.setCurrentIndex(1)
app.processEvents()
window.mode_combo.setCurrentIndex(0)  # Onboard
app.processEvents()
if window.mode_combo.currentData() != "onboard":
    add_bug("MOUSE-FUNC-006", "high", "functional", "Mode combo doesn't switch to Onboard",
            "Select Onboard in mode combo", "Mode = onboard", f"Mode = {window.mode_combo.currentData()}",
            "mouse_gui.py:_mode_selected")

window.mode_combo.setCurrentIndex(1)  # Host
app.processEvents()
if window.mode_combo.currentData() != "host":
    add_bug("MOUSE-FUNC-007", "high", "functional", "Mode combo doesn't switch to Host",
            "Select Host in mode combo", "Mode = host", f"Mode = {window.mode_combo.currentData()}",
            "mouse_gui.py:_mode_selected")

# TEST 7: Profile combo
print("Testing profile combo...")
for i in range(5):
    window.profile_combo.setCurrentIndex(i)
    app.processEvents()
    if window.profile_combo.currentData() != i:
        add_bug(f"MOUSE-FUNC-00{i+8}", "high", "functional", f"Profile combo index {i} broken",
                f"Select Profile {i+1}", f"Profile = {i}", f"Profile = {window.profile_combo.currentData()}",
                "mouse_gui.py:_profile_selected")

# TEST 8: Battery refresh
print("Testing battery...")
window._refresh_battery()
app.processEvents()
# Should not crash

# TEST 9: Layout issues check
layout_issues = check_layout_issues(window)
clipped = [i for i in layout_issues if "CLIPPED" in i]
zero_sized = [i for i in layout_issues if "ZERO SIZE" in i and "QVBoxLayout" not in i and "QGridLayout" not in i and "QStackedLayout" not in i and "QBoxLayout" not in i and "QListView" not in i]
if clipped:
    add_bug("MOUSE-VIS-001", "medium", "visual", "Widgets clipped beyond parent",
            "Render window and check geometry", "All widgets within bounds", f"{len(clipped)} clipped widgets", 
            "mouse_gui.py layout")

# TEST 10: Stylesheet applied
if not window.styleSheet():
    add_bug("MOUSE-VIS-002", "medium", "visual", "Stylesheet not applied to window",
            "Check window.styleSheet()", "Non-empty stylesheet", "Empty stylesheet",
            "mouse_gui.py:main()")

# TEST 11: Visual - render and check colors
img = render_widget(window)
analysis = analyze_image(img)
# Check for expected colors
expected_colors = ["#0d0f14", "#14171e", "#00d4aa", "#e8eaed", "#9aa4b2", "#252a35"]
found_colors = [c[0].lower() for c in analysis["dominant_colors"]]
for ec in expected_colors:
    if ec.lower() not in found_colors:
        add_bug(f"MOUSE-VIS-003-{ec.replace('#','')}", "low", "visual", f"Missing expected color {ec}",
                "Analyze rendered window palette", f"Color {ec} present", f"Color {ec} missing from dominant colors",
                "mouse_gui.py STYLESHEET")

# TEST 12: Tab content height - DPI tab should fit in 620px
dpi_tab = window.tabs.widget(0)
if dpi_tab.sizeHint().height() > 550:
    add_bug("MOUSE-LAYOUT-003", "medium", "layout", "DPI tab content too tall for fixed window",
            "Check DPI tab sizeHint", "Fits within 550px", f"Height = {dpi_tab.sizeHint().height()}px",
            "mouse_gui.py:_dpi_tab")

adv_tab = window.tabs.widget(1)
if adv_tab.sizeHint().height() > 550:
    add_bug("MOUSE-LAYOUT-004", "medium", "layout", "Advanced tab content too tall for fixed window",
            "Check Advanced tab sizeHint", "Fits within 550px", f"Height = {adv_tab.sizeHint().height()}px",
            "mouse_gui.py:_advanced_tab")

# TEST 13: Combo box dropdown arrow rendering (visual check via stylesheet)
# Just verify the stylesheet has the custom dropdown rules
stylesheet = mouse_gui.STYLESHEET
if "QComboBox::drop-down" not in stylesheet:
    add_bug("MOUSE-VIS-004", "medium", "visual", "Custom combo box dropdown arrow missing from stylesheet",
            "Check stylesheet for QComboBox::drop-down", "Custom arrow defined", "Only default arrow",
            "mouse_gui.py STYLESHEET")
if "QComboBox::down-arrow" not in stylesheet:
    add_bug("MOUSE-VIS-005", "medium", "visual", "Custom combo box down-arrow missing from stylesheet",
            "Check stylesheet for QComboBox::down-arrow", "Custom triangle arrow defined", "No custom arrow",
            "mouse_gui.py STYLESHEET")
if "QComboBox QAbstractItemView" not in stylesheet:
    add_bug("MOUSE-VIS-006", "medium", "visual", "Combo box dropdown panel not styled",
            "Check stylesheet for QComboBox QAbstractItemView", "Styled panel with radius", "Default panel",
            "mouse_gui.py STYLESHEET")

# TEST 14: Focus styles
if "QSpinBox:focus" not in stylesheet and "QComboBox:focus" not in stylesheet:
    add_bug("MOUSE-VIS-007", "low", "visual", "Missing focus styles for inputs",
            "Tab through inputs", "Visible focus ring", "No focus indication",
            "mouse_gui.py STYLESHEET")

# TEST 15: Hover states on buttons
if "QPushButton:hover" not in stylesheet:
    add_bug("MOUSE-VIS-008", "low", "visual", "Missing button hover state",
            "Hover button", "Background changes", "No hover feedback",
            "mouse_gui.py STYLESHEET")

# TEST 16: Checked state on preset buttons
if "QPushButton:checked" not in stylesheet:
    add_bug("MOUSE-VIS-009", "medium", "visual", "Missing checked state for preset buttons",
            "Click preset button", "Button shows checked (teal)", "No visual checked state",
            "mouse_gui.py STYLESHEET")

# TEST 17: Window icon
if window.windowIcon().isNull():
    add_bug("MOUSE-VIS-010", "low", "visual", "Window icon not loaded",
            "Check window.windowIcon()", "Valid icon", "Null icon",
            "mouse_gui.py:__init__")

# TEST 18: DPI value label updates
# Trigger a DPI refresh
window._dpi_reply([{"dpi_x": 800, "dpi_y": 800, "lod": 1, "sensor": 1, "default_x": 1600, "default_y": 1600}])
app.processEvents()
if "800" not in window.dpi_value.text():
    add_bug("MOUSE-FUNC-013", "high", "functional", "DPI value label doesn't update",
            "Receive DPI reply", "Label shows 800", f"Label shows '{window.dpi_value.text()}'",
            "mouse_gui.py:_dpi_reply")

# TEST 19: LOD combo updates on DPI reply
if window.lod_combo.currentData() != 1:
    add_bug("MOUSE-FUNC-014", "medium", "functional", "LOD combo doesn't sync with DPI reply",
            "Receive DPI reply with LOD=1", "Combo shows LOD 1", f"Combo shows LOD {window.lod_combo.currentData()}",
            "mouse_gui.py:_dpi_reply")

# TEST 20: Preset highlight sync
window._highlight_preset()
matched = False
for btn in window.presets.buttons():
    if btn.isChecked():
        matched = True
        break
if not matched and window._dpi_x in [400, 800, 1600, 3200, 6400]:
    add_bug("MOUSE-VIS-011", "low", "visual", "Preset button highlight not synced",
            "Refresh DPI", "Matching preset button checked", "No button checked",
            "mouse_gui.py:_highlight_preset")

print(f"\n=== MOUSE GUI TEST COMPLETE: {len(bugs)} BUGS FOUND ===")
for b in bugs:
    print(f"  [{b['severity'].upper()}] {b['bug_id']}: {b['description']}")

import json
with open("/tmp/mouse_bugs.json", "w") as f:
    json.dump(bugs, f, indent=2)

print("Bug report saved to /tmp/mouse_bugs.json")