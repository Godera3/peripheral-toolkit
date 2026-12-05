from PyQt6.QtWidgets import QWidget, QColorDialog, QPushButton, QHBoxLayout, QLabel, QGraphicsDropShadowEffect
from PyQt6.QtGui import QColor, QFont, QFontDatabase
from PyQt6.QtCore import pyqtSignal, Qt

# ── Mature, Professional Color Palette ─────────────────────────────────
# Base: Deep charcoal with subtle blue undertone (easier on eyes than pure black)
SURFACE_0 = "#0d0f14"      # Window background
SURFACE_1 = "#14171e"      # Card background  
SURFACE_2 = "#1c2028"      # Hover/pressed states
SURFACE_3 = "#252a35"      # Borders, dividers

# Content
TEXT_PRIMARY = "#e8eaed"    # Main text - high contrast
TEXT_SECONDARY = "#9aa4b2"  # Labels, descriptions
TEXT_MUTED = "#6b7585"
MUTED = TEXT_MUTED      # Placeholders, disabled
TEXT_ON_ACCENT = "#0d0f14"  # Text on accent backgrounds

# Accent - Professional teal/green (Razer-inspired but refined)
ACCENT = "#00d4a4"          # Primary accent
ACCENT_HOVER = "#00e8b8"    # Hover state
ACCENT_PRESSED = "#00b890"  # Pressed state
ACCENT_DIM = "#00d4a440"    # 25% opacity for backgrounds

# Semantic colors
SUCCESS = "#10b981"         # Green
WARNING = "#f59e0b"         # Amber
DANGER = "#ef4444"          # Red
INFO = "#3b82f6"            # Blue

# Battery-specific (colorblind-safe)
BATTERY_CRITICAL = "#ef4444"
BATTERY_LOW = "#f59e0b"
BATTERY_GOOD = "#10b981"
BATTERY_CHARGING = "#00d4a4"

# Shadows
SHADOW_COLOR = "#00000080"  # 50% black
SHADOW_BLUR = 24
SHADOW_OFFSET = (0, 4)

# ── Typography ─────────────────────────────────────────────────────────
def setup_fonts():
    """Load and return font families."""
    # Use static method - requires QApplication to exist
    families = QFontDatabase.families()
    
    if "Inter" in families:
        return "Inter"
    elif "Inter Variable" in families:
        return "Inter Variable"
    elif "SF Pro Display" in families:
        return "SF Pro Display"
    elif "Segoe UI Variable" in families:
        return "Segoe UI Variable"
    elif "Ubuntu" in families:
        return "Ubuntu"
    return "system-ui"

# Lazy font family - will be initialized when first needed (after QApplication exists)
_FONT_FAMILY = None
_FONT_MONO = None

def get_font_family():
    global _FONT_FAMILY
    if _FONT_FAMILY is None:
        _FONT_FAMILY = setup_fonts()
    return _FONT_FAMILY

def get_font_mono():
    global _FONT_MONO
    if _FONT_MONO is None:
        _FONT_MONO = "JetBrains Mono" if "JetBrains Mono" in QFontDatabase.families() else "monospace"
    return _FONT_MONO

def font(size: int, weight: int = QFont.Weight.Normal) -> QFont:
    f = QFont(get_font_family(), size)
    f.setWeight(weight)
    f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    return f

# ── Stylesheet Generator ───────────────────────────────────────────────
def stylesheet(accent=ACCENT, font_family=None):
    if font_family is None:
        font_family = get_font_family()
    return f"""
    /* ── Base ──────────────────────────────────────────────────────── */
    QWidget {{
        background-color: {SURFACE_0};
        color: {TEXT_PRIMARY};
        font-family: "{font_family}";
        font-size: 13px;
        line-height: 1.5;
    }}

    /* ── Window ────────────────────────────────────────────────────── */
    QWidget#MainWindow {{
        background-color: {SURFACE_0};
        border: 1px solid {SURFACE_3};
        border-radius: 12px;
    }}

    /* ── Cards ─────────────────────────────────────────────────────── */
    QWidget#Card {{
        background-color: {SURFACE_1};
        border: 1px solid {SURFACE_3};
        border-radius: 10px;
    }}
    QWidget#Card:hover {{
        border-color: {accent}60;
    }}

    /* ── Section Title (inside cards) ─────────────────────────────── */
    QLabel#SectionTitle {{
        color: {TEXT_MUTED};
        font-size: 10px;
        font-weight: 600;
        letter-spacing: 0.5px;
        text-transform: uppercase;
        padding-bottom: 4px;
        border-bottom: 1px solid {SURFACE_3};
        margin-bottom: 8px;
    }}

    /* ── Typography ───────────────────────────────────────────────── */
    QLabel#Title {{
        font-size: 22px;
        font-weight: 700;
        color: {TEXT_PRIMARY};
        letter-spacing: -0.5px;
    }}
    QLabel#Subtitle {{
        font-size: 12px;
        font-weight: 400;
        color: {TEXT_SECONDARY};
    }}
    QLabel#Body {{
        font-size: 13px;
        color: {TEXT_PRIMARY};
    }}
    QLabel#Caption {{
        font-size: 11px;
        color: {TEXT_MUTED};
    }}
    QLabel#Badge {{
        font-size: 14px;
        font-weight: 600;
        color: {TEXT_ON_ACCENT};
        background-color: {accent};
        border-radius: 16px;
        padding: 4px 14px;
        min-width: 56px;
        text-align: center;
    }}
    QLabel#Badge--dim {{
        background-color: {accent}30;
        color: {accent};
    }}
    QLabel#Badge--critical {{ background-color: {BATTERY_CRITICAL}; }}
    QLabel#Badge--low {{ background-color: {BATTERY_LOW}; }}
    QLabel#Badge--good {{ background-color: {BATTERY_GOOD}; }}
    QLabel#Badge--charging {{ background-color: {BATTERY_CHARGING}; }}

    /* ── Buttons ──────────────────────────────────────────────────── */
    QPushButton {{
        background-color: {SURFACE_2};
        border: 1px solid {SURFACE_3};
        border-radius: 8px;
        color: {TEXT_PRIMARY};
        padding: 8px 16px;
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {SURFACE_3};
        border-color: {accent}80;
    }}
    QPushButton:pressed {{
        background-color: {accent}30;
        border-color: {accent};
    }}
    QPushButton:disabled {{
        background-color: {SURFACE_1};
        border-color: {SURFACE_3};
        color: {TEXT_MUTED};
    }}
    QPushButton:focus {{
        outline: none;
        border-color: {accent};
    }}

    /* Primary action button */
    QPushButton#Primary {{
        background-color: {accent};
        border-color: {accent};
        color: {TEXT_ON_ACCENT};
    }}
    QPushButton#Primary:hover {{
        background-color: {ACCENT_HOVER};
        border-color: {ACCENT_HOVER};
    }}
    QPushButton#Primary:pressed {{
        background-color: {ACCENT_PRESSED};
        border-color: {ACCENT_PRESSED};
    }}

    /* Toggle-style buttons (EQ modes) */
    QPushButton#Toggle {{
        background-color: transparent;
        border: 1px solid {SURFACE_3};
        border-radius: 8px;
        color: {TEXT_SECONDARY};
        padding: 10px 16px;
        min-height: 20px;
        font-weight: 500;
    }}
    QPushButton#Toggle:hover {{
        border-color: {accent}80;
        color: {TEXT_PRIMARY};
        background-color: {accent}10;
    }}
    QPushButton#Toggle:checked {{
        background-color: {accent}20;
        border-color: {accent};
        color: {accent};
    }}
    QPushButton#Toggle:disabled {{
        border-color: {SURFACE_3};
        color: {TEXT_MUTED};
    }}

    /* Ghost/secondary button */
    QPushButton#Ghost {{
        background-color: transparent;
        border: 1px solid {SURFACE_3};
        color: {TEXT_SECONDARY};
    }}
    QPushButton#Ghost:hover {{
        background-color: {SURFACE_2};
        color: {TEXT_PRIMARY};
        border-color: {SURFACE_3};
    }}

    /* Icon-only button (refresh) */
    QPushButton#IconButton {{
        background-color: transparent;
        border: 1px solid {SURFACE_3};
        border-radius: 12px;
        min-width: 24px;
        max-width: 24px;
        min-height: 24px;
        max-height: 24px;
        padding: 0;
    }}
    QPushButton#IconButton:hover {{
        background-color: {SURFACE_2};
        border-color: {accent}80;
    }}

    /* ── Sliders ──────────────────────────────────────────────────── */
    QSlider::groove:horizontal {{
        border: none;
        height: 6px;
        background: {SURFACE_2};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: {accent};
        width: 18px;
        height: 18px;
        margin: -6px 0;
        border-radius: 9px;
        border: 2px solid {SURFACE_0};
    }}
    QSlider::handle:horizontal:hover {{
        background: {ACCENT_HOVER};
    }}
    QSlider::handle:horizontal:pressed {{
        background: {ACCENT_PRESSED};
    }}
    QSlider::handle:horizontal:disabled {{
        background: {SURFACE_3};
        border-color: {SURFACE_2};
    }}
    QSlider::sub-page:horizontal {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 {accent}, stop:1 {ACCENT_HOVER});
        border-radius: 3px;
    }}
    QSlider::sub-page:horizontal:disabled {{
        background: {SURFACE_3};
    }}
    QSlider::add-page:horizontal {{
        background: {SURFACE_2};
        border-radius: 3px;
    }}

    /* ── Checkboxes ───────────────────────────────────────────────── */
    QCheckBox {{
        spacing: 10px;
        color: {TEXT_PRIMARY};
        font-size: 13px;
    }}
    QCheckBox::indicator {{
        width: 20px;
        height: 20px;
        border: 2px solid {SURFACE_3};
        border-radius: 5px;
        background: {SURFACE_1};
    }}
    QCheckBox::indicator:hover {{
        border-color: {accent}80;
    }}
    QCheckBox::indicator:checked {{
        background: {accent};
        border-color: {accent};
        image: url(data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iOSIgdmlld0JveD0iMCAwIDEyIDkiIGZpbGw9Im5vbmUiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+CjxwYXRoIGQ9Ik0xIDQuNUw0LjUgOEwxMSAxIiBzdHJva2U9IiMwZDAwMDAiIHN0cm9rZS13aWR0aD0iMiIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+Cjwvc3ZnPg==);
    }}
    QCheckBox::indicator:disabled {{
        border-color: {SURFACE_3};
        background: {SURFACE_1};
    }}
    QCheckBox::indicator:checked:disabled {{
        background: {SURFACE_3};
        border-color: {SURFACE_3};
    }}

    /* ── ComboBox / Select ────────────────────────────────────────── */
    QComboBox {{
        background-color: {SURFACE_1};
        border: 1px solid {SURFACE_3};
        border-radius: 8px;
        color: {TEXT_PRIMARY};
        padding: 8px 16px;
        min-height: 20px;
    }}
    QComboBox:hover {{
        border-color: {accent}80;
    }}
    QComboBox:focus {{
        border-color: {accent};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox::down-arrow {{
        image: url(data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iOCIgdmlld0JveD0iMCAwIDEyIDgiIGZpbGw9Im5vbmUiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+CjxwYXRoIGQ9Ik0xIDEuNUw2IDYuNUwxMSAxLjUiIHN0cm9rZT0iIzk5YTFiMiIgc3Ryb2tlLXdpZHRoPSIyIiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz4KPC9zdmc+);
    }}
    QComboBox QAbstractItemView {{
        background-color: {SURFACE_1};
        border: 1px solid {SURFACE_3};
        border-radius: 8px;
        selection-background-color: {accent}30;
        selection-color: {accent};
        outline: none;
        padding: 4px;
    }}
    QComboBox QAbstractItemView::item {{
        padding: 8px 12px;
        border-radius: 6px;
        color: {TEXT_PRIMARY};
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {SURFACE_2};
    }}

    /* ── Menus ────────────────────────────────────────────────────── */
    QMenu {{
        background-color: {SURFACE_1};
        border: 1px solid {SURFACE_3};
        border-radius: 10px;
        padding: 6px;
    }}
    QMenu::item {{
        padding: 8px 24px 8px 16px;
        border-radius: 6px;
        color: {TEXT_PRIMARY};
    }}
    QMenu::item:selected {{
        background-color: {SURFACE_2};
    }}
    QMenu::separator {{
        height: 1px;
        background: {SURFACE_3};
        margin: 6px 12px;
    }}
    QMenu::icon {{
        padding-left: 8px;
    }}

    /* ── Tooltips ─────────────────────────────────────────────────── */
    QToolTip {{
        background-color: {SURFACE_1};
        border: 1px solid {SURFACE_3};
        border-radius: 8px;
        color: {TEXT_PRIMARY};
        padding: 8px 12px;
        font-size: 12px;
    }}

    /* ── Scrollbars ───────────────────────────────────────────────── */
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {SURFACE_3};
        border-radius: 4px;
        min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {accent}80;
    }}
    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QScrollBar::add-page:vertical,
    QScrollBar::sub-page:vertical {{
        background: transparent;
    }}

    /* ── Progress Bars ────────────────────────────────────────────── */
    QProgressBar {{
        background-color: {SURFACE_2};
        border: none;
        border-radius: 4px;
        height: 8px;
        text-align: center;
        color: {TEXT_PRIMARY};
        font-size: 11px;
    }}
    QProgressBar::chunk {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 {accent}, stop:1 {ACCENT_HOVER});
        border-radius: 4px;
    }}

    /* ── Separators ───────────────────────────────────────────────── */
    QFrame[frameShape="4"] {{
        color: {SURFACE_3};
    }}
    """

def card(title: str, parent=None):
    """Create a styled card widget with section title."""
    from PyQt6.QtWidgets import QVBoxLayout
    w = QWidget(objectName="Card")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(18, 16, 18, 18)
    lay.setSpacing(12)
    
    # Add subtle shadow
    shadow = QGraphicsDropShadowEffect()
    shadow.setBlurRadius(SHADOW_BLUR)
    shadow.setOffset(*SHADOW_OFFSET)
    shadow.setColor(QColor(SHADOW_COLOR))
    w.setGraphicsEffect(shadow)
    
    lbl = QLabel(title.upper(), objectName="SectionTitle")
    lay.addWidget(lbl)
    return w, lay


class ColorPicker(QWidget):
    colorChanged = pyqtSignal(str)
    
    def __init__(self, default_hex):
        super().__init__()
        self.current_color = default_hex
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        
        # Preset colors - more refined palette
        presets = [
            "#ef4444",  # Red
            "#f97316",  # Orange
            "#f59e0b",  # Amber
            "#eab308",  # Yellow
            "#22c55e",  # Green
            "#10b981",  # Emerald
            "#00d4a4",  # Teal (Razer)
            "#06b6d4",  # Cyan
            "#3b82f6",  # Blue
            "#8b5cf6",  # Violet
            "#d946ef",  # Fuchsia
            "#ec4899",  # Pink
            "#ffffff",  # White
        ]
        
        for c in presets:
            btn = QPushButton()
            btn.setFixedSize(28, 28)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {c};
                    border: 2px solid {SURFACE_3};
                    border-radius: 14px;
                }}
                QPushButton:hover {{
                    border-color: {c};
                }}
            """)
            btn.setToolTip(c.upper())
            btn.clicked.connect(lambda checked, col=c: self.set_color(col))
            layout.addWidget(btn)
            
        layout.addStretch()
        
        # Current color display
        self.hex_label = QLabel(default_hex.upper(), objectName="Caption")
        self.hex_label.setStyleSheet(f"""
            background-color: {SURFACE_2};
            border: 1px solid {SURFACE_3};
            border-radius: 6px;
            padding: 6px 12px;
            font-family: "{get_font_mono()}";
            font-size: 11px;
            min-width: 80px;
            text-align: center;
        """)
        layout.addWidget(self.hex_label)
        
        # Color preview swatch
        self.preview = QLabel()
        self.preview.setFixedSize(24, 24)
        self.preview.setStyleSheet(f"""
            background-color: {default_hex};
            border: 1px solid {SURFACE_3};
            border-radius: 6px;
        """)
        layout.addWidget(self.preview)
        
        self.btn_custom = QPushButton("Custom…", objectName="Ghost")
        self.btn_custom.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_custom.setFixedSize(80, 32)
        self.btn_custom.clicked.connect(self.open_picker)
        layout.addWidget(self.btn_custom)

    def set_color(self, hexc):
        self.current_color = hexc
        self.hex_label.setText(hexc.upper())
        self.preview.setStyleSheet(f"""
            background-color: {hexc};
            border: 1px solid {SURFACE_3};
            border-radius: 6px;
        """)
        self.colorChanged.emit(hexc)

    def open_picker(self):
        c = QColorDialog.getColor(QColor(self.current_color), self, "Select Chroma Color")
        if c.isValid():
            self.set_color(c.name())


def get_battery_badge_style(level: int, charging: bool = False) -> str:
    """Return objectName for battery badge based on level."""
    if charging:
        return "Badge--charging"
    elif level < 20:
        return "Badge--critical"
    elif level < 50:
        return "Badge--low"
    else:
        return "Badge--good"


def apply_shadow(widget: QWidget, blur: int = SHADOW_BLUR, offset=(0, 4), color=SHADOW_COLOR):
    """Apply drop shadow to any widget."""
    shadow = QGraphicsDropShadowEffect()
    shadow.setBlurRadius(blur)
    shadow.setOffset(*offset)
    shadow.setColor(QColor(color))
    widget.setGraphicsEffect(shadow)
    return shadow