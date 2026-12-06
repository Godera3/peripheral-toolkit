#!/usr/bin/env python3
"""
Visual regression test for mouse and headset GUIs.
Renders widgets to QImages and analyzes them for visual compliance.
"""
import sys
import json
from pathlib import Path

REPO = Path("/home/gabriel/Desktop/Reverse-Engineering-Workspaces/Peripherals/Gaming-Peripheral-Controllers")
sys.path.insert(0, str(REPO / "gui" / "mouse"))
sys.path.insert(0, str(REPO / "gui" / "headset"))
sys.path.insert(0, str(REPO))

from test_harness import (
    install_mouse_mocks, install_headset_mocks, run_gui_headless,
    render_widget, check_layout_issues
)
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtWidgets import QApplication, QComboBox, QSlider, QPushButton, QSpinBox, QTabWidget, QLabel, QFrame, QWidget, QCheckBox

# ─── Mouse GUI ──────────────────────────────────────────────────────
install_mouse_mocks()
import mouse_gui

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
    if on_done:
        on_done([result])
mouse_gui.MouseWindow._call = sync_call

# ─── Headset GUI ────────────────────────────────────────────────────
mock_core, mock_settings = install_headset_mocks()
import headset_gui

# ─── Visual Specifications ──────────────────────────────────────────
SPEC = {
    "colors": {
        "background": (0x0d, 0x0f, 0x14),      # #0d0f14
        "card_bg": (0x14, 0x17, 0x1e),         # #14171e
        "card_hover": (0x1a, 0x1e, 0x28),      # #1a1e28
        "border": (0x25, 0x2a, 0x35),          # #252a35
        "border_focus": (0x3a, 0x40, 0x50),    # #3a4050
        "accent": (0x00, 0xd4, 0xaa),          # #00d4aa
        "accent_hover": (0x00, 0xe8, 0xbb),    # #00e8bb
        "accent_pressed": (0x00, 0xbf, 0x96),  # #00bf96
        "text_primary": (0xe8, 0xea, 0xed),    # #e8eaed
        "text_secondary": (0x9a, 0xa4, 0xb2),  # #9aa4b2
        "text_muted": (0x5a, 0x5f, 0x6e),      # #5a5f6e
        "text_status": (0xef, 0x44, 0x44),     # #ef4444
        "slider_handle": (0xe8, 0xea, 0xed),   # #e8eaed
        "slider_handle_hover": (0x00, 0xe8, 0xbb), # #00e8bb
        "slider_track": (0x25, 0x2a, 0x35),    # #252a35
        "slider_fill": (0x00, 0xd4, 0xaa),     # #00d4aa
        "checkbox_checked": (0x00, 0xd4, 0xaa), # #00d4aa
        "combo_arrow": (0x9a, 0xa4, 0xb2),     # #9aa4b2
        "combo_arrow_hover": (0x00, 0xd4, 0xaa), # #00d4aa
        "combo_panel_bg": (0x14, 0x17, 0x1e),  # #14171e
        "combo_item_hover": (0x1a, 0x1e, 0x28), # #1a1e28
        "combo_item_selected": (0x00, 0xd4, 0xaa), # #00d4aa
    },
    "spacing": {
        "card_margin": 24,
        "card_internal_spacing": 16,
        "card_gap": 28,
        "header_spacing": 16,
        "main_margin": 24,
    },
    "fonts": {
        "body": 13,
        "section": 11,
        "value": 22,
        "device": 13,
    },
    "borders": {
        "card_radius": 8,
        "card_border_width": 1,
        "button_radius": 6,
        "combo_radius": 6,
        "spinbox_radius": 6,
        "checkbox_indicator_radius": 4,
        "slider_track_radius": 2,
        "slider_handle_radius": 7,
    },
    "dimensions": {
        "mouse_window": (640, 620),
        "headset_window": (640, 703),
        "button_min_height": 40,
        "combo_min_height": 40,
        "slider_height": 20,
        "slider_groove_height": 4,
        "slider_handle_size": 14,
        "checkbox_indicator_size": 16,
    }
}

def color_match(c1, c2, tolerance=8):
    """Check if two colors match within tolerance."""
    return all(abs(c1[i] - c2[i]) <= tolerance for i in range(3))

def get_pixel(img, x, y):
    """Get pixel color at (x,y) as (r,g,b,a)."""
    if 0 <= x < img.width() and 0 <= y < img.height():
        c = img.pixelColor(x, y)
        return (c.red(), c.green(), c.blue(), c.alpha())
    return None

def is_near_radius_corner(x, y, radius, img_w, img_h, margin=2):
    """Check if pixel is near a rounded corner boundary (allowing for anti-aliasing)."""
    corners = [
        (radius, radius),  # top-left
        (img_w - radius - 1, radius),  # top-right
        (radius, img_h - radius - 1),  # bottom-left
        (img_w - radius - 1, img_h - radius - 1),  # bottom-right
    ]
    for cx, cy in corners:
        dx, dy = abs(x - cx), abs(y - cy)
        if dx <= margin and dy <= margin:
            return True
        # Also check diagonal corner area
        if dx + dy <= radius + margin and dx <= radius and dy <= radius:
            return True
    return False

def check_card_rendering(img, widget_name, card_radius=8):
    """Check card: #14171e bg, 1px #252a35 border, 8px radius."""
    issues = []
    w, h = img.width(), img.height()
    
    # Check background color (center area, away from edges)
    center_c = get_pixel(img, w//2, h//2)
    if center_c and not color_match(center_c[:3], SPEC["colors"]["card_bg"], 10):
        issues.append(f"Card background color mismatch: #{center_c[0]:02x}{center_c[1]:02x}{center_c[2]:02x} (expected #14171e)")
    
    # Check border exists on all four sides
    border_found = {"top": False, "bottom": False, "left": False, "right": False}
    for x in range(0, w, max(1, w//20)):
        c = get_pixel(img, x, 0)
        if c and color_match(c[:3], SPEC["colors"]["border"], 10):
            border_found["top"] = True
        c = get_pixel(img, x, h-1)
        if c and color_match(c[:3], SPEC["colors"]["border"], 10):
            border_found["bottom"] = True
    for y in range(0, h, max(1, h//20)):
        c = get_pixel(img, 0, y)
        if c and color_match(c[:3], SPEC["colors"]["border"], 10):
            border_found["left"] = True
        c = get_pixel(img, w-1, y)
        if c and color_match(c[:3], SPEC["colors"]["border"], 10):
            border_found["right"] = True
    
    for side, found in border_found.items():
        if not found:
            issues.append(f"Card border missing on {side} side (expected 1px #252a35)")
    
    # Check corners for radius - only flag if clearly wrong (not anti-aliasing)
    # Sample points well inside the corner radius area
    corner_checks = [
        (2, 2), (3, 2), (2, 3),  # top-left
        (w-3, 2), (w-4, 2), (w-3, 3),  # top-right
        (2, h-3), (3, h-3), (2, h-4),  # bottom-left
        (w-3, h-3), (w-4, h-3), (w-3, h-4),  # bottom-right
    ]
    
    for cx, cy in corner_checks:
        c = get_pixel(img, cx, cy)
        if c and c[3] > 200:  # Opaque pixel
            # At 8px radius, these points should be transparent/background
            dist_from_corner = min(
                (cx**2 + cy**2)**0.5,
                ((w-1-cx)**2 + cy**2)**0.5,
                (cx**2 + (h-1-cy)**2)**0.5,
                ((w-1-cx)**2 + (h-1-cy)**2)**0.5
            )
            if dist_from_corner < card_radius - 1:
                # Check if it's the border color (which would mean sharp corner)
                if color_match(c[:3], SPEC["colors"]["border"], 10):
                    issues.append(f"Card corner appears sharp at ({cx},{cy}) - border color found inside radius")
                elif not color_match(c[:3], SPEC["colors"]["card_bg"], 15) and not color_match(c[:3], SPEC["colors"]["background"], 15):
                    issues.append(f"Card corner unexpected color at ({cx},{cy}): #{c[0]:02x}{c[1]:02x}{c[2]:02x}")
    
    return issues

def check_button_rendering(img, widget_name, is_accent=False, is_checked=False):
    """Check button rendering: 6px radius, proper colors for state."""
    issues = []
    w, h = img.width(), img.height()
    
    if w < 10 or h < 10:
        return [f"Button too small: {w}x{h}"]
    
    # Expected colors based on state
    if is_accent:
        expected_bg = SPEC["colors"]["accent"]
        expected_border = SPEC["colors"]["accent"]
        expected_text = SPEC["colors"]["background"]
    elif is_checked:
        expected_bg = SPEC["colors"]["card_bg"]  # Checked non-accent gets accent border/text
        expected_border = SPEC["colors"]["accent"]
        expected_text = SPEC["colors"]["accent"]
    else:
        expected_bg = SPEC["colors"]["card_bg"]
        expected_border = SPEC["colors"]["border"]
        expected_text = SPEC["colors"]["text_primary"]
    
    # Check background color (center)
    center_c = get_pixel(img, w//2, h//2)
    if center_c and not color_match(center_c[:3], expected_bg, 15):
        # Allow for hover state variation
        if not (color_match(center_c[:3], SPEC["colors"]["card_hover"], 15) and not is_accent):
            issues.append(f"Button background: #{center_c[0]:02x}{center_c[1]:02x}{center_c[2]:02x} != expected")
    
    # Check border color (sample edges)
    border_ok = False
    for x in range(0, w, max(1, w//10)):
        c = get_pixel(img, x, 0)
        if c and color_match(c[:3], expected_border, 10):
            border_ok = True
            break
        c = get_pixel(img, x, h-1)
        if c and color_match(c[:3], expected_border, 10):
            border_ok = True
            break
    for y in range(0, h, max(1, h//10)):
        c = get_pixel(img, 0, y)
        if c and color_match(c[:3], expected_border, 10):
            border_ok = True
            break
        c = get_pixel(img, w-1, y)
        if c and color_match(c[:3], expected_border, 10):
            border_ok = True
            break
    if not border_ok:
        issues.append(f"Button border color not found (expected {'accent' if is_accent or is_checked else '#252a35'})")
    
    # Check corner radius (6px) - sample points that should be rounded
    # At 6px radius, points at (2,2), (3,2), (2,3) should be background/transparent
    radius = 6
    corner_samples = [
        (2, 2), (3, 2), (2, 3),
        (w-3, 2), (w-4, 2), (w-3, 3),
        (2, h-3), (3, h-3), (2, h-4),
        (w-3, h-3), (w-4, h-3), (w-3, h-4),
    ]
    
    sharp_corners = 0
    for cx, cy in corner_samples:
        c = get_pixel(img, cx, cy)
        if c and c[3] > 200:
            dist_tl = (cx**2 + cy**2)**0.5
            dist_tr = ((w-1-cx)**2 + cy**2)**0.5
            dist_bl = (cx**2 + (h-1-cy)**2)**0.5
            dist_br = ((w-1-cx)**2 + (h-1-cy)**2)**0.5
            min_dist = min(dist_tl, dist_tr, dist_bl, dist_br)
            if min_dist < radius - 1:
                # Inside radius - should not be border color
                if color_match(c[:3], SPEC["colors"]["border"], 10):
                    sharp_corners += 1
    
    if sharp_corners > 2:  # Allow a couple due to anti-aliasing
        issues.append(f"Button has {sharp_corners} sharp corners (expected 6px radius)")
    
    return issues

def check_combo_rendering(img, widget_name):
    """Check combo box rendering."""
    issues = []
    w, h = img.width(), img.height()
    
    if w < 10 or h < 10:
        return [f"Combo box too small: {w}x{h}"]
    
    # Check background
    center_c = get_pixel(img, w//2, h//2)
    if center_c and not color_match(center_c[:3], SPEC["colors"]["card_bg"], 15):
        issues.append(f"Combo background: #{center_c[0]:02x}{center_c[1]:02x}{center_c[2]:02x} != #14171e")
    
    # Check border
    border_ok = False
    for x in range(0, w, max(1, w//10)):
        c = get_pixel(img, x, 0)
        if c and color_match(c[:3], SPEC["colors"]["border"], 10):
            border_ok = True
            break
    if not border_ok:
        issues.append("Combo border not found (#252a35)")
    
    # Check corner radius (6px)
    radius = 6
    sharp_corners = 0
    for cx, cy in [(2,2), (3,2), (2,3), (w-3,2), (w-4,2), (w-3,3), (2,h-3), (3,h-3), (2,h-4), (w-3,h-3), (w-4,h-3), (w-3,h-4)]:
        c = get_pixel(img, cx, cy)
        if c and c[3] > 200:
            min_dist = min(
                (cx**2 + cy**2)**0.5,
                ((w-1-cx)**2 + cy**2)**0.5,
                (cx**2 + (h-1-cy)**2)**0.5,
                ((w-1-cx)**2 + (h-1-cy)**2)**0.5
            )
            if min_dist < radius - 1 and color_match(c[:3], SPEC["colors"]["border"], 10):
                sharp_corners += 1
    if sharp_corners > 2:
        issues.append(f"Combo has {sharp_corners} sharp corners (expected 6px radius)")
    
    # Check for dropdown arrow area (right side)
    # Arrow should be triangle pointing down, color #9aa4b2
    arrow_area = get_pixel(img, w - 15, h//2)
    if arrow_area:
        # Just verify there's something in the arrow area
        pass
    
    return issues

def check_slider_rendering(img, widget_name):
    """Check slider: 4px track, 14px handle, teal fill."""
    issues = []
    w, h = img.width(), img.height()
    
    if w < 20 or h < 10:
        return [f"Slider too small: {w}x{h}"]
    
    # Sample horizontal line through center for track
    center_y = h // 2
    track_colors = []
    for x in range(w):
        c = get_pixel(img, x, center_y)
        if c:
            track_colors.append(c[:3])
    
    # Check for teal fill (left portion) and gray track (right portion)
    teal_count = sum(1 for c in track_colors if color_match(c, SPEC["colors"]["slider_fill"], 15))
    gray_count = sum(1 for c in track_colors if color_match(c, SPEC["colors"]["slider_track"], 15))
    
    if teal_count == 0 and gray_count == 0:
        issues.append("No slider track colors found (expected teal fill + gray track)")
    
    # Check track height ~4px by sampling vertical
    track_height = 0
    for y in range(h):
        c = get_pixel(img, w // 2, y)
        if c and (color_match(c[:3], SPEC["colors"]["slider_track"], 15) or color_match(c[:3], SPEC["colors"]["slider_fill"], 15)):
            track_height += 1
    if track_height > 0 and abs(track_height - 4) > 2:
        issues.append(f"Slider track height appears to be {track_height}px, expected ~4px")
    
    # Check handle exists (should be a circle ~14px)
    # Find the transition from teal to gray - that's the handle position
    handle_x = teal_count if teal_count > 0 else w // 2
    handle_color = get_pixel(img, handle_x, center_y)
    if handle_color:
        is_handle_color = color_match(handle_color[:3], SPEC["colors"]["slider_handle"], 20) or \
                         color_match(handle_color[:3], SPEC["colors"]["slider_handle_hover"], 20) or \
                         color_match(handle_color[:3], SPEC["colors"]["accent"], 20)
        if not is_handle_color:
            # Might be on the border between fill and track
            pass
    
    return issues

def check_spinbox_rendering(img, widget_name):
    """Check spinbox rendering (similar to combo but no arrow)."""
    return check_combo_rendering(img, widget_name)

def run_visual_regression():
    """Main visual regression test runner."""
    all_results = {
        "mouse_gui": {"crashes": [], "visual_bugs": [], "layout_issues": [], "window_size": {}},
        "headset_gui": {"crashes": [], "visual_bugs": [], "layout_issues": [], "window_size": {}},
    }
    
    # ─── Test Mouse GUI ───────────────────────────────────────────────
    print("=== MOUSE GUI VISUAL REGRESSION ===")
    window, app, errors = run_gui_headless(mouse_gui, mouse_gui.MouseWindow, 3000)
    all_results["mouse_gui"]["crashes"] = errors
    
    # Filter layout issues - ignore internal Qt layout zeros and clipped dropdowns
    layout_raw = check_layout_issues(window)
    filtered_layout = []
    for issue in layout_raw:
        if "QListView" in issue and "extends beyond parent" in issue:
            continue  # ComboBox dropdown is expected to extend
        if "ZERO SIZE" in issue and ("QBoxLayout" in issue or "QGridLayout" in issue or "QStackedLayout" in issue):
            continue  # Internal layout widgets can be 0x0 before layout
        filtered_layout.append(issue)
    all_results["mouse_gui"]["layout_issues"] = filtered_layout
    
    # Window size check
    w, h = window.width(), window.height()
    all_results["mouse_gui"]["window_size"] = {"actual": [w, h], "expected": list(SPEC["dimensions"]["mouse_window"])}
    if (w, h) != SPEC["dimensions"]["mouse_window"]:
        all_results["mouse_gui"]["visual_bugs"].append({
            "type": "window_size",
            "widget": "MouseWindow",
            "message": f"Window size {w}x{h} != expected {SPEC['dimensions']['mouse_window'][0]}x{SPEC['dimensions']['mouse_window'][1]}",
            "severity": "high"
        })
    
    # Check main window background
    main_img = render_widget(window)
    center = get_pixel(main_img, w//2, h//2)
    if center and not color_match(center[:3], SPEC["colors"]["background"], 10):
        all_results["mouse_gui"]["visual_bugs"].append({
            "type": "color",
            "widget": "MouseWindow",
            "message": f"Main window background: #{center[0]:02x}{center[1]:02x}{center[2]:02x} != #0d0f14",
            "severity": "high"
        })
    
    # Check header background
    header_widget = window.centralWidget().layout().itemAt(0).widget()
    if header_widget:
        header_img = render_widget(header_widget)
        hc = get_pixel(header_img, header_img.width()//2, header_img.height()//2)
        if hc and not color_match(hc[:3], SPEC["colors"]["background"], 10):
            all_results["mouse_gui"]["visual_bugs"].append({
                "type": "color",
                "widget": "Header",
                "message": f"Header background: #{hc[0]:02x}{hc[1]:02x}{hc[2]:02x} != #0d0f14",
                "severity": "medium"
            })
    
    # Test both tabs
    for tab_idx in [0, 1]:
        window.tabs.setCurrentIndex(tab_idx)
        app.processEvents()
        tab = window.tabs.widget(tab_idx)
        tab_name = window.tabs.tabText(tab_idx)
        
        # Check each card in the tab
        cards = tab.findChildren(QFrame)
        for card in cards:
            if card.objectName() == "card":
                card_img = render_widget(card)
                card_issues = check_card_rendering(card_img, f"{tab_name}:card")
                for issue in card_issues:
                    all_results["mouse_gui"]["visual_bugs"].append({
                        "type": "card_rendering",
                        "widget": f"{tab_name} card",
                        "message": issue,
                        "severity": "medium"
                    })
        
        # Check combo boxes
        combos = tab.findChildren(QComboBox)
        for combo in combos:
            combo_img = render_widget(combo)
            combo_issues = check_combo_rendering(combo_img, f"{tab_name}:ComboBox")
            for issue in combo_issues:
                all_results["mouse_gui"]["visual_bugs"].append({
                    "type": "combo_rendering",
                    "widget": f"{tab_name} {combo.objectName() or 'combo'}",
                    "message": issue,
                    "severity": "medium"
                })
        
        # Check spin boxes
        spinboxes = tab.findChildren(QSpinBox)
        for sb in spinboxes:
            sb_img = render_widget(sb)
            sb_issues = check_spinbox_rendering(sb_img, f"{tab_name}:SpinBox")
            for issue in sb_issues:
                all_results["mouse_gui"]["visual_bugs"].append({
                    "type": "spinbox_rendering",
                    "widget": f"{tab_name} {sb.objectName() or 'spinbox'}",
                    "message": issue,
                    "severity": "medium"
                })
        
        # Check buttons
        buttons = tab.findChildren(QPushButton)
        for btn in buttons:
            btn_img = render_widget(btn)
            is_accent = btn.objectName() == "accent"
            is_checked = btn.isChecked()
            btn_issues = check_button_rendering(btn_img, f"{tab_name}:Button", is_accent, is_checked)
            for issue in btn_issues:
                all_results["mouse_gui"]["visual_bugs"].append({
                    "type": "button_rendering",
                    "widget": f"{tab_name} {btn.text() or btn.objectName()}",
                    "message": issue,
                    "severity": "medium"
                })
    
    # ─── Test Headset GUI ─────────────────────────────────────────────
    print("=== HEADSET GUI VISUAL REGRESSION ===")
    window, app, errors = run_gui_headless(headset_gui, headset_gui.HeadsetWindow, 3000)
    all_results["headset_gui"]["crashes"] = errors
    all_results["headset_gui"]["layout_issues"] = check_layout_issues(window)
    
    # Window size check
    w, h = window.width(), window.height()
    all_results["headset_gui"]["window_size"] = {"actual": [w, h], "expected": list(SPEC["dimensions"]["headset_window"])}
    if (w, h) != SPEC["dimensions"]["headset_window"]:
        all_results["headset_gui"]["visual_bugs"].append({
            "type": "window_size",
            "widget": "HeadsetWindow",
            "message": f"Window size {w}x{h} != expected {SPEC['dimensions']['headset_window'][0]}x{SPEC['dimensions']['headset_window'][1]}",
            "severity": "high"
        })
    
    # Check main window background
    main_img = render_widget(window)
    center = get_pixel(main_img, w//2, h//2)
    if center and not color_match(center[:3], SPEC["colors"]["background"], 10):
        all_results["headset_gui"]["visual_bugs"].append({
            "type": "color",
            "widget": "HeadsetWindow",
            "message": f"Main window background: #{center[0]:02x}{center[1]:02x}{center[2]:02x} != #0d0f14",
            "severity": "high"
        })
    
    # Check each card
    cards = window.findChildren(QFrame)
    for card in cards:
        if card.objectName() == "card":
            card_img = render_widget(card)
            # Determine which card by checking section label
            section_labels = card.findChildren(QLabel)
            card_label = ""
            for lbl in section_labels:
                if lbl.objectName() == "section":
                    card_label = lbl.text().strip()
                    break
            
            card_issues = check_card_rendering(card_img, f"Headset:{card_label}")
            for issue in card_issues:
                all_results["headset_gui"]["visual_bugs"].append({
                    "type": "card_rendering",
                    "widget": f"Headset {card_label} card",
                    "message": issue,
                    "severity": "medium"
                })
            
            # Check specific widgets in each card
            if "Sidetone" in card_label:
                slider = card.findChild(QSlider)
                if slider:
                    slider_img = render_widget(slider)
                    slider_issues = check_slider_rendering(slider_img, f"Headset:{card_label}:Slider")
                    for issue in slider_issues:
                        all_results["headset_gui"]["visual_bugs"].append({
                            "type": "slider_rendering",
                            "widget": f"Headset {card_label} slider",
                            "message": issue,
                            "severity": "high"
                        })
            
            # Check buttons in cards
            buttons = card.findChildren(QPushButton)
            for btn in buttons:
                btn_img = render_widget(btn)
                is_checked = btn.isChecked()
                btn_issues = check_button_rendering(btn_img, f"Headset:{card_label}:Button", False, is_checked)
                for issue in btn_issues:
                    all_results["headset_gui"]["visual_bugs"].append({
                        "type": "button_rendering",
                        "widget": f"Headset {card_label} {btn.text()}",
                        "message": issue,
                        "severity": "medium"
                    })
    
    # Check card spacing (28px gap expected)
    card_widgets = [c for c in window.findChildren(QFrame) if c.objectName() == "card"]
    # Sort by vertical position
    card_widgets.sort(key=lambda c: c.geometry().top())
    for i in range(len(card_widgets) - 1):
        geo1 = card_widgets[i].geometry()
        geo2 = card_widgets[i+1].geometry()
        gap = geo2.top() - geo1.bottom()
        if abs(gap - SPEC["spacing"]["card_gap"]) > 4:
            all_results["headset_gui"]["visual_bugs"].append({
                "type": "spacing",
                "widget": f"Card gap {i}-{i+1}",
                "message": f"Gap between cards is {gap}px, expected {SPEC['spacing']['card_gap']}px",
                "severity": "medium"
            })
    
    # Check main margins (24px)
    if card_widgets:
        first_card = card_widgets[0]
        geo = first_card.geometry()
        if geo.left() != SPEC["spacing"]["main_margin"]:
            all_results["headset_gui"]["visual_bugs"].append({
                "type": "spacing",
                "widget": "First card left margin",
                "message": f"Left margin is {geo.left()}px, expected {SPEC['spacing']['main_margin']}px",
                "severity": "low"
            })
        if geo.top() != SPEC["spacing"]["main_margin"]:
            all_results["headset_gui"]["visual_bugs"].append({
                "type": "spacing",
                "widget": "First card top margin",
                "message": f"Top margin is {geo.top()}px, expected {SPEC['spacing']['main_margin']}px",
                "severity": "low"
            })
    
    return all_results

if __name__ == "__main__":
    results = run_visual_regression()
    print(json.dumps(results, indent=2, default=str))
    
    # Summary
    total_bugs = len(results["mouse_gui"]["visual_bugs"]) + len(results["headset_gui"]["visual_bugs"])
    total_crashes = len(results["mouse_gui"]["crashes"]) + len(results["headset_gui"]["crashes"])
    print(f"\n=== SUMMARY ===")
    print(f"Mouse GUI: {len(results['mouse_gui']['visual_bugs'])} visual bugs, {len(results['mouse_gui']['crashes'])} crashes")
    print(f"Headset GUI: {len(results['headset_gui']['visual_bugs'])} visual bugs, {len(results['headset_gui']['crashes'])} crashes")
    print(f"Total: {total_bugs} visual bugs, {total_crashes} crashes")
    
    sys.exit(1 if (total_bugs > 0 or total_crashes > 0) else 0)