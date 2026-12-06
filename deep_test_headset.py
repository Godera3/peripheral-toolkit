#!/usr/bin/env python3
"""
Deep functional test for Headset GUI - run directly without subagents.
"""
import sys
from pathlib import Path

REPO = Path("/home/gabriel/Desktop/Reverse-Engineering-Workspaces/Peripherals/Gaming-Peripheral-Controllers")
sys.path.insert(0, str(REPO / "gui" / "headset"))
sys.path.insert(0, str(REPO))

from test_harness import install_headset_mocks, run_gui_headless, render_widget, analyze_image, check_layout_issues

mock_core, mock_settings = install_headset_mocks()
import headset_gui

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

print("=== DEEP TEST: HEADSET GUI ===")

window, app, errors = run_gui_headless(headset_gui, headset_gui.HeadsetWindow, 2000)

# Capture initial settings volume BEFORE any tests modify it
initial_settings_volume = window._settings.get("sidetone_volume")

if errors:
    for e in errors:
        add_bug("HEADSET-CRASH-001", "critical", "functional", "Unhandled exception during init", 
                "Launch GUI", "Clean startup", e, "headset_gui.py")

# TEST 1: Fixed size
if window.minimumSize() != window.maximumSize():
    add_bug("HEADSET-LAYOUT-001", "high", "layout", "Window not fixed size",
            "Check window.sizePolicy()", "Fixed 640x703", f"Min={window.minimumSize()}, Max={window.maximumSize()}", 
            "headset_gui.py:__init__")

# TEST 2: No scroll areas
from PyQt6.QtWidgets import QScrollArea
scroll_areas = window.findChildren(QScrollArea)
if scroll_areas:
    add_bug("HEADSET-LAYOUT-002", "high", "layout", "Scroll areas present",
            "Find QScrollArea children", "Zero scroll areas", f"Found {len(scroll_areas)} scroll areas",
            "headset_gui.py")

# TEST 3: EQ button order matches device cycle (music/custom/game/movie)
print("Testing EQ button order...")
eq_order = [b.text().lower() for b in window.eq_buttons.buttons()]
expected_order = ["music", "custom", "game", "movie"]
if eq_order != expected_order:
    add_bug("HEADSET-FUNC-001", "high", "functional", "EQ button order doesn't match device cycle",
            "Check eq_buttons order", "music/custom/game/movie", f"Got {eq_order}",
            "headset_gui.py:_init__ EQ card")

# TEST 4: Sidetone mode button order (auto/on/off)
sidetone_order = [b.text().lower() for b in window.sidetone_modes.buttons()]
expected_sidetone = ["auto", "on", "off"]
if sidetone_order != expected_sidetone:
    add_bug("HEADSET-FUNC-002", "high", "functional", "Sidetone mode button order wrong",
            "Check sidetone_modes order", "auto/on/off", f"Got {sidetone_order}",
            "headset_gui.py:_init__ Sidetone card")

# TEST 5: Sidetone slider range 0-100
if (window.sidetone_slider.minimum(), window.sidetone_slider.maximum()) != (0, 100):
    add_bug("HEADSET-FUNC-003", "high", "functional", "Sidetone slider range not 0-100",
            "Check slider min/max", "0-100", f"({window.sidetone_slider.minimum()}, {window.sidetone_slider.maximum()})",
            "headset_gui.py:_init__ sidetone_slider")

# TEST 6: Sidetone slider fixed height policy
from PyQt6.QtWidgets import QSizePolicy
if window.sidetone_slider.sizePolicy().verticalPolicy() != QSizePolicy.Policy.Fixed:
    add_bug("HEADSET-FUNC-004", "high", "functional", "Sidetone slider not fixed vertical policy",
            "Check slider sizePolicy", "Fixed vertical", f"Policy = {window.sidetone_slider.sizePolicy().verticalPolicy()}",
            "headset_gui.py:_init__ sidetone_slider.setSizePolicy")

# TEST 7: Sidetone slider fixed height 20px
if window.sidetone_slider.height() != 20:
    # May not be laid out yet, check fixedHeight
    if window.sidetone_slider.maximumHeight() != 20 and window.sidetone_slider.minimumHeight() != 20:
        add_bug("HEADSET-FUNC-005", "medium", "visual", "Sidetone slider not 20px fixed height",
                "Check slider fixedHeight", "20px", f"Height constraints: min={window.sidetone_slider.minimumHeight()}, max={window.sidetone_slider.maximumHeight()}",
                "headset_gui.py:_init__ sidetone_slider.setFixedHeight")

# TEST 8: Battery card shows level and state
window._battery_reply({"level": 75, "charging": False, "connected": True})
app.processEvents()
if "75%" not in window.battery_value.text():
    add_bug("HEADSET-FUNC-006", "high", "functional", "Battery value doesn't update",
            "Receive battery reply", "Shows 75%", f"Shows '{window.battery_value.text()}'",
            "headset_gui.py:_battery_reply")
if "Discharging" not in window.battery_state.text():
    add_bug("HEADSET-FUNC-007", "high", "functional", "Battery state doesn't show Discharging",
            "Receive battery reply with charging=false", "Shows Discharging", f"Shows '{window.battery_state.text()}'",
            "headset_gui.py:_battery_reply")

# TEST 9: Battery charging state (property 0x2A)
window._battery_reply({"level": 50, "charging": True, "connected": True})
app.processEvents()
if "Charging" not in window.battery_state.text():
    add_bug("HEADSET-FUNC-008", "critical", "functional", "Charging state not detected (property 0x2A bug)",
            "Receive battery reply with charging=true", "Shows Charging", f"Shows '{window.battery_state.text()}'",
            "headset_gui.py:_battery_reply / core.py get_battery_detailed")

# TEST 10: Battery disconnected retry logic
print("Testing battery disconnected retry...")
mock_core.battery = {"level": -1, "charging": False, "connected": False}
window._battery_retries = 0
window._refresh_battery()
app.processEvents()
# Should retry twice then show disconnected
# This is async so hard to test fully, but verify retry counter logic exists

# TEST 11: EQ button clicks
print("Testing EQ buttons...")
for mode in ["music", "custom", "game", "movie"]:
    for btn in window.eq_buttons.buttons():
        if btn.text().lower() == mode:
            btn.click()
            app.processEvents()
            if mock_core.eq != mode:
                add_bug(f"HEADSET-FUNC-00{9+expected_order.index(mode)}", "high", "functional", f"EQ button {mode} doesn't set mode",
                        f"Click {mode} button", f"Core eq = {mode}", f"Core eq = {mock_core.eq}",
                        "headset_gui.py:_set_eq")

# TEST 12: Sidetone AUTO mode starts daemon
print("Testing sidetone AUTO...")
window._set_sidetone_mode("auto")
import headset_gui as hg_module
hg_module.POOL.waitForDone(1000)
app.processEvents()
if mock_settings.data.get("sidetone_mode") != "auto":
    add_bug("HEADSET-FUNC-013", "high", "functional", "Sidetone AUTO not saved to settings",
            "Click AUTO button", "Settings sidetone_mode = auto", f"Settings = {mock_settings.data.get('sidetone_mode')}",
            "headset_gui.py:_set_sidetone_mode")

# TEST 13: Sidetone ON mode stops daemon and writes hardware
window._set_sidetone_mode("on")
hg_module.POOL.waitForDone(1000)
app.processEvents()
if mock_settings.data.get("sidetone_mode") != "on":
    add_bug("HEADSET-FUNC-014", "high", "functional", "Sidetone ON not saved to settings",
            "Click ON button", "Settings sidetone_mode = on", f"Settings = {mock_settings.data.get('sidetone_mode')}",
            "headset_gui.py:_set_sidetone_mode")

# TEST 14: Sidetone OFF mode stops daemon and writes hardware
window._set_sidetone_mode("off")
hg_module.POOL.waitForDone(1000)
app.processEvents()
if mock_settings.data.get("sidetone_mode") != "off":
    add_bug("HEADSET-FUNC-015", "high", "functional", "Sidetone OFF not saved to settings",
            "Click OFF button", "Settings sidetone_mode = off", f"Settings = {mock_settings.data.get('sidetone_mode')}",
            "headset_gui.py:_set_sidetone_mode")

# TEST 15: Sidetone slider persistence
print("Testing sidetone slider persistence...")
window.sidetone_slider.setValue(45)
window._sidetone_commit()
# Wait for thread pool
import headset_gui as hg_module
hg_module.POOL.waitForDone(1000)
app.processEvents()
if mock_settings.data.get("sidetone_volume") != 45:
    add_bug("HEADSET-FUNC-016", "high", "functional", "Sidetone volume not persisted to settings",
            "Move slider to 45, release", "Settings sidetone_volume = 45", f"Settings = {mock_settings.data.get('sidetone_volume')}",
            "headset_gui.py:_sidetone_commit")
if mock_core.sidetone_volume != 45:
    add_bug("HEADSET-FUNC-017", "high", "functional", "Sidetone volume not written to hardware",
            "Move slider to 45, release", "Core sidetone_volume = 45", f"Core = {mock_core.sidetone_volume}",
            "headset_gui.py:_sidetone_commit")

# TEST 16: Lighting toggle
print("Testing lighting...")
window.lights_button.setChecked(True)
window._lights_toggled(True)
app.processEvents()
if not mock_core.lights_on:
    add_bug("HEADSET-FUNC-018", "high", "functional", "Lights ON not written to hardware",
            "Toggle lights button ON", "Core lights_on = True", f"Core = {mock_core.lights_on}",
            "headset_gui.py:_lights_toggled")

window.lights_button.setChecked(False)
window._lights_toggled(False)
app.processEvents()
if mock_core.lights_on:
    add_bug("HEADSET-FUNC-019", "high", "functional", "Lights OFF not written to hardware",
            "Toggle lights button OFF", "Core lights_on = False", f"Core = {mock_core.lights_on}",
            "headset_gui.py:_lights_toggled")

# TEST 17: Color picker (mock - just verify method exists)
if not hasattr(window, '_pick_color'):
    add_bug("HEADSET-FUNC-020", "medium", "functional", "Color picker method missing",
            "Check _pick_color method", "Method exists", "Method missing",
            "headset_gui.py")

# TEST 18: Link state display
window._link_reply(1)
app.processEvents()
if "2.4" not in window.link_state.text():
    add_bug("HEADSET-FUNC-021", "medium", "functional", "Link state doesn't show 2.4 GHz",
            "Receive link_state=1", "Shows 2.4 GHz", f"Shows '{window.link_state.text()}'",
            "headset_gui.py:_link_reply")

window._link_reply(0)
app.processEvents()
if "Bluetooth" not in window.link_state.text():
    add_bug("HEADSET-FUNC-022", "medium", "functional", "Link state doesn't show Bluetooth",
            "Receive link_state=0", "Shows Bluetooth", f"Shows '{window.link_state.text()}'",
            "headset_gui.py:_link_reply")

# TEST 19: Firmware display
window._firmware_reply("5.115.0.0")
app.processEvents()
if "5.115.0.0" not in window.firmware_label.text():
    add_bug("HEADSET-FUNC-023", "medium", "functional", "Firmware version not displayed",
            "Receive firmware reply", "Shows 5.115.0.0", f"Shows '{window.firmware_label.text()}'",
            "headset_gui.py:_firmware_reply")

# TEST 20: Sidetone daemon status in status bar
# First set mode to auto (which starts daemon)
window._set_sidetone_mode("auto")
app.processEvents()
window._service_reply(True)
app.processEvents()
if "MIC-AWARE" not in window.status.text():
    add_bug("HEADSET-VIS-001", "low", "visual", "Status bar doesn't show MIC-AWARE for AUTO+daemon running",
            "Service active, mode AUTO", "Shows MIC-AWARE", f"Shows '{window.status.text()}'",
            "headset_gui.py:_status_mode")

# Now stop daemon while mode is still auto
window._service_reply(False)
app.processEvents()
if "DAEMON STOPPED" not in window.status.text():
    add_bug("HEADSET-VIS-002", "low", "visual", "Status bar doesn't show DAEMON STOPPED for AUTO+daemon stopped",
            "Service inactive, mode AUTO", "Shows DAEMON STOPPED", f"Shows '{window.status.text()}'",
            "headset_gui.py:_status_mode")

# TEST 21: Layout issues
layout_issues = check_layout_issues(window)
clipped = [i for i in layout_issues if "CLIPPED" in i]
if clipped:
    add_bug("HEADSET-VIS-003", "medium", "visual", "Widgets clipped beyond parent",
            "Render window and check geometry", "All widgets within bounds", f"{len(clipped)} clipped widgets", 
            "headset_gui.py layout")

# TEST 22: Visual - color palette
img = render_widget(window)
analysis = analyze_image(img)
expected_colors = ["#0d0f14", "#14171e", "#00d4aa", "#e8eaed", "#9aa4b2", "#252a35"]
found_colors = [c[0].lower() for c in analysis["dominant_colors"]]
for ec in expected_colors:
    if ec.lower() not in found_colors:
        add_bug(f"HEADSET-VIS-004-{ec.replace('#','')}", "low", "visual", f"Missing expected color {ec}",
                "Analyze rendered window palette", f"Color {ec} present", f"Color {ec} missing",
                "headset_gui.py STYLESHEET")

# TEST 23: Sidetone slider visual - 4px track, 14px handle
slider_img = render_widget(window.sidetone_slider)
slider_analysis = analyze_image(slider_img)
# Check for teal (#00d4aa) in slider - indicates filled track
teal_found = any("00d4aa" in c[0].lower() or "00d4aa" in c[0].lower() for c in slider_analysis["dominant_colors"])
if not teal_found:
    add_bug("HEADSET-VIS-005", "medium", "visual", "Sidetone slider track not rendering teal fill",
            "Render slider at 60%", "Teal fill visible", "No teal in slider colors",
            "headset_gui.py STYLESHEET QSlider::sub-page")

# TEST 24: Window icon
if window.windowIcon().isNull():
    add_bug("HEADSET-VIS-006", "low", "visual", "Window icon not loaded",
            "Check window.windowIcon()", "Valid icon", "Null icon",
            "headset_gui.py:__init__")

# TEST 25: Thread pool single-threaded
import headset_gui as hg_module
if hg_module.POOL.maxThreadCount() != 1:
    add_bug("HEADSET-ASYNC-001", "high", "async", "Thread pool not single-threaded",
            "Check POOL.maxThreadCount()", "1", f"{hg_module.POOL.maxThreadCount()}",
            "headset_gui.py POOL = QThreadPool()")

# TEST 26: Cleanup on quit - emitter disconnects
# Hard to test without actual quit, but verify shutdown method exists
if not hasattr(headset_gui, 'main') or 'aboutToQuit' not in open(headset_gui.__file__).read():
    add_bug("HEADSET-ASYNC-002", "medium", "async", "Missing cleanup on app quit",
            "Check main() for aboutToQuit.connect(shutdown)", "Cleanup registered", "No cleanup",
            "headset_gui.py:main()")

# TEST 27: Stylesheet applied
if not window.styleSheet():
    add_bug("HEADSET-VIS-007", "medium", "visual", "Stylesheet not applied to window",
            "Check window.styleSheet()", "Non-empty stylesheet", "Empty stylesheet",
            "headset_gui.py:main()")

# TEST 28: EQ polling timer (2s)
# Verify timer exists and connected
# Check in __init__

# TEST 29: Battery polling timer (15s)
# Check in __init__

# TEST 30: Initial settings load - sidetone volume from settings (check BEFORE slider test modifies it)
# This is checked at the start, saved in initial_settings_volume
if initial_settings_volume != 66:
    add_bug("HEADSET-FUNC-024", "medium", "functional", "Initial sidetone volume not loaded from settings",
            "Launch GUI with saved settings", "Loads 66 from settings", f"Loaded {initial_settings_volume}",
            "headset_gui.py:_init__")

print(f"\n=== HEADSET GUI TEST COMPLETE: {len(bugs)} BUGS FOUND ===")
for b in bugs:
    print(f"  [{b['severity'].upper()}] {b['bug_id']}: {b['description']}")

import json
with open("/tmp/headset_bugs.json", "w") as f:
    json.dump(bugs, f, indent=2)

print("Bug report saved to /tmp/headset_bugs.json")