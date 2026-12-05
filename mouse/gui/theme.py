#!/usr/bin/env python3
"""
Logitech HID++ Control — Theme System
Premium dark theme with Logitech G-inspired accents.
"""
from PyQt6.QtWidgets import QWidget, QGraphicsDropShadowEffect, QColorDialog, QPushButton, QHBoxLayout, QLabel
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter, QBrush, QPen
from PyQt6.QtCore import pyqtSignal, Qt, QRect, QPoint, QSize, QPropertyAnimation, QEasingCurve, QTimer, QObject, pyqtProperty

# ─── Color Palette ──────────────────────────────────────────────────────────
class Colors:
    # Core surfaces (layered depth)
    BG_0 = QColor("#0a0c10")        # Deepest - window background
    BG_1 = QColor("#11141a")        # Cards, panels
    BG_2 = QColor("#1a1e28")        # Hover states
    BG_3 = QColor("#232835")        # Active/focus borders
    
    # Content
    TEXT_0 = QColor("#f0f2f5")      # Primary text
    TEXT_1 = QColor("#b8bcc8")      # Secondary
    TEXT_2 = QColor("#888e9e")      # Muted
    TEXT_3 = QColor("#5a5f6e")      # Disabled/placeholder
    
    # Accent - Logitech G cyan/teal
    ACCENT = QColor("#00d4aa")
    ACCENT_HOVER = QColor("#00e8bb")
    ACCENT_PRESS = QColor("#00bf96")
    ACCENT_DIM = QColor("#00d4aa33")
    ACCENT_GLOW = QColor("#00d4aa66")
    
    # Semantic
    SUCCESS = QColor("#10b981")
    WARNING = QColor("#f59e0b")
    DANGER = QColor("#ef4444")
    INFO = QColor("#3b82f6")
    
    # Battery gradients
    BAT_CRITICAL = QColor("#ef4444")
    BAT_LOW = QColor("#f59e0b")
    BAT_GOOD = QColor("#10b981")
    BAT_CHARGING = QColor("#00d4aa")
    
    # Borders
    BORDER = QColor("#2a2f3e")
    BORDER_FOCUS = QColor("#00d4aa")
    
    # Shadows
    SHADOW_1 = QColor("#00000040")  # Subtle
    SHADOW_2 = QColor("#00000080")  # Medium
    SHADOW_3 = QColor("#000000c0")  # Strong

# ─── Typography ─────────────────────────────────────────────────────────────
class Fonts:
    _loaded = False
    
    @classmethod
    def setup(cls):
        if cls._loaded:
            return
        cls._loaded = True
        
        # Try to load Inter
        for path in [
            "/usr/share/fonts/truetype/inter/Inter-Regular.ttf",
            "/usr/share/fonts/truetype/inter/Inter-Medium.ttf",
            "/usr/share/fonts/truetype/inter/Inter-SemiBold.ttf",
            "/usr/share/fonts/truetype/inter/Inter-Bold.ttf",
            "/usr/local/share/fonts/inter/Inter-Regular.ttf",
        ]:
            try:
                QFontDatabase.addApplicationFont(path)
            except:
                pass
    
    @classmethod
    def get_family(cls) -> str:
        cls.setup()
        if "Inter" in QFontDatabase.families():
            return "Inter"
        if "Inter Variable" in QFontDatabase.families():
            return "Inter Variable"
        # Fallbacks
        for f in ["SF Pro Display", "Segoe UI Variable", "Ubuntu", "Roboto", "Noto Sans"]:
            if f in QFontDatabase.families():
                return f
        return "system-ui"
    
    @classmethod
    def regular(cls, size: int) -> QFont:
        f = QFont(cls.get_family(), size)
        f.setWeight(QFont.Weight.Normal)
        f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        return f
    
    @classmethod
    def medium(cls, size: int) -> QFont:
        f = QFont(cls.get_family(), size)
        f.setWeight(QFont.Weight.Medium)
        f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        return f
    
    @classmethod
    def semibold(cls, size: int) -> QFont:
        f = QFont(cls.get_family(), size)
        f.setWeight(QFont.Weight.SemiBold)
        f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        return f
    
    @classmethod
    def bold(cls, size: int) -> QFont:
        f = QFont(cls.get_family(), size)
        f.setWeight(QFont.Weight.Bold)
        f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        return f
    
    @classmethod
    def mono(cls, size: int) -> QFont:
        f = QFont("JetBrains Mono", size)
        if "JetBrains Mono" not in QFontDatabase.families():
            f = QFont("Fira Code", size)
        if "Fira Code" not in QFontDatabase.families():
            f = QFont("Monospace", size)
        f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        return f

# ─── Animations ─────────────────────────────────────────────────────────────
class Animations:
    FAST = 120
    NORMAL = 200
    SLOW = 300
    EASE = QEasingCurve.Type.OutCubic
    EASE_BOUNCE = QEasingCurve.Type.OutBack
    
    @staticmethod
    def fade_in(widget, duration=NORMAL, start=0.0, end=1.0):
        anim = QPropertyAnimation(widget, b"windowOpacity" if hasattr(widget, "setWindowOpacity") else b"opacity")
        anim.setDuration(duration)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(Animations.EASE)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        return anim
    
    @staticmethod
    def slide(widget, prop, start, end, duration=NORMAL):
        anim = QPropertyAnimation(widget, prop)
        anim.setDuration(duration)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(Animations.EASE)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        return anim

# ─── Shadows ────────────────────────────────────────────────────────────────
def apply_shadow(widget, level=1, color=None):
    """Apply layered shadow to widget."""
    shadow = QGraphicsDropShadowEffect()
    shadow.setBlurRadius([8, 16, 24][min(level, 2)])
    shadow.setOffset(0, [2, 4, 8][min(level, 2)])
    shadow.setColor(color or [Colors.SHADOW_1, Colors.SHADOW_2, Colors.SHADOW_3][min(level, 2)])
    widget.setGraphicsEffect(shadow)
    return shadow

def card_shadow(widget):
    """Standard card shadow."""
    return apply_shadow(widget, 1)

def elevated_shadow(widget):
    """Elevated element shadow."""
    return apply_shadow(widget, 2)

def modal_shadow(widget):
    """Modal/dropdown shadow."""
    return apply_shadow(widget, 3)

# ─── Gradients ──────────────────────────────────────────────────────────────
def accent_gradient(vertical=False) -> QLinearGradient:
    """Standard accent gradient."""
    g = QLinearGradient(0, 0, 1, 0 if not vertical else 1)
    g.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
    g.setColorAt(0, Colors.ACCENT)
    g.setColorAt(1, Colors.ACCENT_HOVER)
    return g

def battery_gradient(level: int) -> QLinearGradient:
    """Battery level gradient."""
    g = QLinearGradient(0, 0, 1, 0)
    g.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
    if level < 20:
        g.setColorAt(0, Colors.BAT_CRITICAL)
        g.setColorAt(1, QColor("#ff7878"))
    elif level < 50:
        g.setColorAt(0, Colors.BAT_LOW)
        g.setColorAt(1, QColor("#ffcc00"))
    else:
        g.setColorAt(0, Colors.BAT_GOOD)
        g.setColorAt(1, Colors.ACCENT)
    return g

def surface_gradient() -> QLinearGradient:
    """Subtle surface highlight."""
    g = QLinearGradient(0, 0, 0, 1)
    g.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
    g.setColorAt(0, Colors.BG_2)
    g.setColorAt(1, Colors.BG_1)
    return g

# ─── Spacing System ─────────────────────────────────────────────────────────
class Space:
    XS = 4
    SM = 8
    MD = 12
    LG = 16
    XL = 20
    XXL = 28
    XXXL = 36

# ─── Border Radius ──────────────────────────────────────────────────────────
class Radius:
    XS = 4
    SM = 6
    MD = 8
    LG = 10
    XL = 12
    XXL = 16
    FULL = 9999

# ─── Stylesheet Generator ───────────────────────────────────────────────────
def stylesheet() -> str:
    c = Colors
    s = Space
    r = Radius
    
    return f"""
    /* ═══════════════════════════════════════════════════════════════
       BASE
       ══════════════════════════════════════════════════════════════ */
    QWidget {{
        background-color: {c.BG_0.name()};
        color: {c.TEXT_0.name()};
        font-family: "{Fonts.get_family()}";
        font-size: 13px;
        line-height: 1.5;
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       WINDOW
       ══════════════════════════════════════════════════════════════ */
    QWidget#MainWindow {{
        background-color: {c.BG_0.name()};
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.LG}px;
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       SCROLL AREAS
       ══════════════════════════════════════════════════════════════ */
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: {s.XS}px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {c.BORDER.name()};
        border-radius: 4px;
        min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {c.ACCENT.name()}80;
    }}
    QScrollBar::handle:vertical:pressed {{
        background: {c.ACCENT.name()};
    }}
    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QScrollBar::add-page:vertical,
    QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 8px;
        margin: 0 {s.XS}px;
    }}
    QScrollBar::handle:horizontal {{
        background: {c.BORDER.name()};
        border-radius: 4px;
        min-width: 30px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {c.ACCENT.name()}80;
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       GROUP BOX (Cards)
       ══════════════════════════════════════════════════════════════ */
    QGroupBox {{
        background-color: {c.BG_1.name()};
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.LG}px;
        margin-top: {s.LG}px;
        padding-top: {s.LG}px;
        font-weight: 600;
        color: {c.TEXT_0.name()};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: {s.LG}px;
        padding: 0 {s.SM}px;
        color: {c.TEXT_2.name()};
        font-size: 10px;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       TYPOGRAPHY
       ══════════════════════════════════════════════════════════════ */
    QLabel#Title {{
        font-size: 24px;
        font-weight: 700;
        color: {c.TEXT_0.name()};
        letter-spacing: -0.5px;
    }}
    QLabel#Subtitle {{
        font-size: 12px;
        font-weight: 400;
        color: {c.TEXT_1.name()};
    }}
    QLabel#Badge {{
        font-size: 14px;
        font-weight: 600;
        color: #0a0c10;
        background-color: {c.ACCENT.name()};
        border-radius: {r.FULL}px;
        padding: 4px {s.LG}px;
        min-width: 64px;
        text-align: center;
    }}
    QLabel#Badge--dim {{
        background-color: {c.ACCENT_DIM.name()};
        color: {c.ACCENT.name()};
    }}
    QLabel#Badge--critical {{ background-color: {c.BAT_CRITICAL.name()}; }}
    QLabel#Badge--low {{ background-color: {c.BAT_LOW.name()}; }}
    QLabel#Badge--good {{ background-color: {c.BAT_GOOD.name()}; }}
    QLabel#Badge--charging {{ background-color: {c.BAT_CHARGING.name()}; }}
    QLabel#Caption {{
        font-size: 11px;
        color: {c.TEXT_2.name()};
    }}
    QLabel#Body {{
        font-size: 13px;
        color: {c.TEXT_0.name()};
    }}
    QLabel#Mono {{
        font-family: "{Fonts.mono(13).family()}";
        font-size: 12px;
        color: {c.TEXT_1.name()};
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       BUTTONS
       ══════════════════════════════════════════════════════════════ */
    QPushButton {{
        background-color: {c.BG_2.name()};
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.MD}px;
        color: {c.TEXT_0.name()};
        padding: {s.SM}px {s.LG}px;
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {c.BG_3.name()};
        border-color: {c.ACCENT.name()}80;
    }}
    QPushButton:pressed {{
        background-color: {c.ACCENT_DIM.name()};
        border-color: {c.ACCENT.name()};
    }}
    QPushButton:disabled {{
        background-color: {c.BG_1.name()};
        border-color: {c.BORDER.name()};
        color: {c.TEXT_3.name()};
    }}
    QPushButton:focus {{
        outline: none;
        border-color: {c.ACCENT.name()};
    }}
    
    /* Primary action */
    QPushButton#Primary {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c.ACCENT.name()}, stop:1 {c.ACCENT_HOVER.name()});
        border: none;
        color: #0a0c10;
    }}
    QPushButton#Primary:hover {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c.ACCENT_HOVER.name()}, stop:1 {c.ACCENT.name()});
    }}
    QPushButton#Primary:pressed {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c.ACCENT_PRESS.name()}, stop:1 {c.ACCENT.name()});
    }}
    
    /* Ghost/Secondary */
    QPushButton#Ghost {{
        background-color: transparent;
        border: 1px solid {c.BORDER.name()};
        color: {c.TEXT_1.name()};
    }}
    QPushButton#Ghost:hover {{
        background-color: {c.BG_2.name()};
        color: {c.TEXT_0.name()};
        border-color: {c.BORDER.name()};
    }}
    QPushButton#Ghost:pressed {{
        background-color: {c.ACCENT_DIM.name()};
    }}
    
    /* Icon button */
    QPushButton#IconButton {{
        background-color: transparent;
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.FULL}px;
        min-width: 28px;
        max-width: 28px;
        min-height: 28px;
        max-height: 28px;
        padding: 0;
    }}
    QPushButton#IconButton:hover {{
        background-color: {c.BG_2.name()};
        border-color: {c.ACCENT.name()}80;
    }}
    
    /* Toggle button (DPI presets, etc.) */
    QPushButton#Toggle {{
        background-color: transparent;
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.MD}px;
        color: {c.TEXT_1.name()};
        padding: {s.SM}px {s.LG}px;
        min-height: 20px;
        font-weight: 500;
    }}
    QPushButton#Toggle:hover {{
        border-color: {c.ACCENT.name()}80;
        color: {c.TEXT_0.name()};
        background-color: {c.ACCENT_DIM.name()};
    }}
    QPushButton#Toggle:checked {{
        background-color: {c.ACCENT_DIM.name()};
        border-color: {c.ACCENT.name()};
        color: {c.ACCENT.name()};
    }}
    QPushButton#Toggle:disabled {{
        border-color: {c.BORDER.name()};
        color: {c.TEXT_3.name()};
    }}
    
    /* Danger button */
    QPushButton#Danger {{
        background-color: transparent;
        border: 1px solid {c.DANGER.name()}40;
        color: {c.DANGER.name()};
    }}
    QPushButton#Danger:hover {{
        background-color: {c.DANGER.name()}15;
        border-color: {c.DANGER.name()};
    }}
    QPushButton#Danger:pressed {{
        background-color: {c.DANGER.name()}30;
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       SLIDERS
       ══════════════════════════════════════════════════════════════ */
    QSlider::groove:horizontal {{
        border: none;
        height: 6px;
        background: {c.BORDER.name()};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: {c.ACCENT.name()};
        width: 18px;
        height: 18px;
        margin: -6px 0;
        border-radius: 9px;
        border: 2px solid {c.BG_0.name()};
    }}
    QSlider::handle:horizontal:hover {{
        background: {c.ACCENT_HOVER.name()};
    }}
    QSlider::handle:horizontal:pressed {{
        background: {c.ACCENT_PRESS.name()};
    }}
    QSlider::handle:horizontal:disabled {{
        background: {c.BORDER.name()};
        border-color: {c.BG_2.name()};
    }}
    QSlider::sub-page:horizontal {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c.ACCENT.name()}, stop:1 {c.ACCENT_HOVER.name()});
        border-radius: 3px;
    }}
    QSlider::sub-page:horizontal:disabled {{
        background: {c.BORDER.name()};
    }}
    QSlider::add-page:horizontal {{
        background: {c.BORDER.name()};
        border-radius: 3px;
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       SPIN BOXES
       ══════════════════════════════════════════════════════════════ */
    QSpinBox {{
        background-color: {c.BG_1.name()};
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.MD}px;
        color: {c.TEXT_0.name()};
        padding: {s.SM}px {s.LG}px;
        min-width: 80px;
    }}
    QSpinBox:hover {{
        border-color: {c.ACCENT.name()}80;
    }}
    QSpinBox:focus {{
        border-color: {c.ACCENT.name()};
    }}
    QSpinBox::up-button, QSpinBox::down-button {{
        border: none;
        background: transparent;
        width: 24px;
        border-radius: {r.XS}px;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
        background: {c.ACCENT_DIM.name()};
    }}
    QSpinBox::up-arrow, QSpinBox::down-arrow {{
        width: 10px;
        height: 10px;
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       COMBO BOXES
       ══════════════════════════════════════════════════════════════ */
    QComboBox {{
        background-color: {c.BG_1.name()};
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.MD}px;
        color: {c.TEXT_0.name()};
        padding: {s.SM}px {s.LG}px;
        min-height: 20px;
    }}
    QComboBox:hover {{
        border-color: {c.ACCENT.name()}80;
    }}
    QComboBox:focus {{
        border-color: {c.ACCENT.name()};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox::down-arrow {{
        image: url(data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iOCIgdmlld0JveD0iMCAwIDEyIDgiIGZpbGw9Im5vbmUiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+CjxwYXRoIGQ9Ik0xIDEuNUw2IDYuNUwxMSAxLjUiIHN0cm9rZT0iIzk5YTFiMiIgc3Ryb2tlLXdpZHRoPSIyIiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz4KPC9zdmc+);
    }}
    QComboBox QAbstractItemView {{
        background-color: {c.BG_1.name()};
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.MD}px;
        selection-background-color: {c.ACCENT_DIM.name()};
        selection-color: {c.ACCENT.name()};
        outline: none;
        padding: {s.XS}px;
    }}
    QComboBox QAbstractItemView::item {{
        padding: {s.SM}px {s.LG}px;
        border-radius: {r.SM}px;
        color: {c.TEXT_0.name()};
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {c.BG_2.name()};
    }}
    QComboBox QAbstractItemView::item:selected {{
        background-color: {c.ACCENT_DIM.name()};
        color: {c.ACCENT.name()};
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       CHECKBOXES
       ══════════════════════════════════════════════════════════════ */
    QCheckBox {{
        spacing: {s.SM}px;
        color: {c.TEXT_0.name()};
        font-size: 13px;
    }}
    QCheckBox::indicator {{
        width: 20px;
        height: 20px;
        border: 2px solid {c.BORDER.name()};
        border-radius: {r.SM}px;
        background: {c.BG_1.name()};
    }}
    QCheckBox::indicator:hover {{
        border-color: {c.ACCENT.name()}80;
    }}
    QCheckBox::indicator:checked {{
        background: {c.ACCENT.name()};
        border-color: {c.ACCENT.name()};
        image: url(data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iOSIgdmlld0JveD0iMCAwIDEyIDkiIGZpbGw9Im5vbmUiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+CjxwYXRoIGQ9Ik0xIDQuNUw0LjUgOEwxMSAxIiBzdHJva2U9IiMwZDAwMDAiIHN0cm9rZS13aWR0aD0iMiIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+Cjwvc3ZnPg==);
    }}
    QCheckBox::indicator:disabled {{
        border-color: {c.BORDER.name()};
        background: {c.BG_1.name()};
    }}
    QCheckBox::indicator:checked:disabled {{
        background: {c.BORDER.name()};
        border-color: {c.BORDER.name()};
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       TABS
       ══════════════════════════════════════════════════════════════ */
    QTabWidget::pane {{
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.MD}px;
        background: {c.BG_1.name()};
        margin-top: -1px;
    }}
    QTabBar::tab {{
        background: transparent;
        border: none;
        padding: {s.SM}px {s.XL}px;
        color: {c.TEXT_1.name()};
        font-weight: 500;
        font-size: 13px;
    }}
    QTabBar::tab:hover {{
        color: {c.TEXT_0.name()};
    }}
    QTabBar::tab:selected {{
        color: {c.ACCENT.name()};
        border-bottom: 2px solid {c.ACCENT.name()};
    }}
    QTabBar::tab:disabled {{
        color: {c.TEXT_3.name()};
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       MENUS & TOOLTIPS
       ══════════════════════════════════════════════════════════════ */
    QMenu {{
        background-color: {c.BG_1.name()};
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.MD}px;
        padding: {s.XS}px;
    }}
    QMenu::item {{
        padding: {s.SM}px {s.XL}px {s.SM}px {s.LG}px;
        border-radius: {r.SM}px;
        color: {c.TEXT_0.name()};
    }}
    QMenu::item:selected {{
        background-color: {c.BG_2.name()};
    }}
    QMenu::separator {{
        height: 1px;
        background: {c.BORDER.name()};
        margin: {s.XS}px {s.LG}px;
    }}
    QMenu::icon {{
        padding-left: {s.SM}px;
    }}
    
    QToolTip {{
        background-color: {c.BG_1.name()};
        border: 1px solid {c.BORDER.name()};
        border-radius: {r.MD}px;
        color: {c.TEXT_0.name()};
        padding: {s.SM}px {s.LG}px;
        font-size: 12px;
    }}
    
    /* ═══════════════════════════════════════════════════════════════
       PROGRESS BARS
       ═════════════════════════════════════════════════════════════ */
    QProgressBar {{
        background-color: {c.BORDER.name()};
        border: none;
        border-radius: 4px;
        height: 8px;
        text-align: center;
        color: {c.TEXT_0.name()};
        font-size: 11px;
    }}
    QProgressBar::chunk {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c.ACCENT.name()}, stop:1 {c.ACCENT_HOVER.name()});
        border-radius: 4px;
    }}
    
    /* ══════════════════════════════════════════════════════════════
       SEPARATORS
       ══════════════════════════════════════════════════════════════ */
    QFrame[frameShape="4"] {{
        color: {c.BORDER.name()};
    }}
    """

# ─── Helper Widgets ────────────────────────────────────────────────────────
def card(title: str, parent=None, elevated=False):
    """Create a styled card widget with section title."""
    from PyQt6.QtWidgets import QVBoxLayout
    w = QWidget(objectName="Card")
    if elevated:
        elevated_shadow(w)
    else:
        card_shadow(w)
    lay = QVBoxLayout(w)
    lay.setContentsMargins(Space.LG, Space.LG, Space.LG, Space.LG)
    lay.setSpacing(Space.MD)
    lbl = QLabel(title.upper(), objectName="Caption")
    lbl.setStyleSheet("font-weight: 600; letter-spacing: 0.5px;")
    lay.addWidget(lbl)
    return w, lay

# ─── Color Picker ───────────────────────────────────────────────────────────
class ColorPicker(QWidget):
    colorChanged = pyqtSignal(str)
    
    def __init__(self, default_hex):
        super().__init__()
        self.current_color = default_hex
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(s.SM)
        
        # Preset colors - refined palette
        presets = [
            ("#ef4444", "Red"),
            ("#f97316", "Orange"),
            ("#f59e0b", "Amber"),
            ("#eab308", "Yellow"),
            ("#22c55e", "Green"),
            ("#10b981", "Emerald"),
            ("#00d4aa", "Teal"),
            ("#06b6d4", "Cyan"),
            ("#3b82f6", "Blue"),
            ("#8b5cf6", "Violet"),
            ("#d946ef", "Fuchsia"),
            ("#ec4899", "Pink"),
            ("#ffffff", "White"),
            ("#0a0c10", "Black"),
        ]
        
        for hexc, name in presets:
            btn = QPushButton()
            btn.setFixedSize(28, 28)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(name)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {hexc};
                    border: 2px solid {Colors.BORDER.name()};
                    border-radius: 14px;
                }}
                QPushButton:hover {{
                    border-color: {hexc};
                }}
            """)
            btn.clicked.connect(lambda checked, col=hexc: self.set_color(col))
            layout.addWidget(btn)
            
        layout.addStretch()
        
        # Current color display
        self.hex_label = QLabel(default_hex.upper(), objectName="Caption")
        self.hex_label.setStyleSheet(f"""
            background-color: {Colors.BG_2.name()};
            border: 1px solid {Colors.BORDER.name()};
            border-radius: {Radius.SM}px;
            padding: {Space.SM}px {Space.LG}px;
            font-family: "{Fonts.mono(11).family()}";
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
            border: 1px solid {Colors.BORDER.name()};
            border-radius: {Radius.SM}px;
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
            border: 1px solid {Colors.BORDER.name()};
            border-radius: {Radius.SM}px;
        """)
        self.colorChanged.emit(hexc)

    def open_picker(self):
        c = QColorDialog.getColor(QColor(self.current_color), self, "Select Color")
        if c.isValid():
            self.set_color(c.name())

# ─── Battery Badge Helper ───────────────────────────────────────────────────
def battery_badge_style(level: int, charging: bool = False) -> str:
    """Return objectName for battery badge based on level."""
    if charging:
        return "Badge--charging"
    elif level < 20:
        return "Badge--critical"
    elif level < 50:
        return "Badge--low"
    else:
        return "Badge--good"

def get_battery_color(level: int, charging: bool = False) -> QColor:
    """Get color for battery level."""
    if charging:
        return Colors.BAT_CHARGING
    elif level < 20:
        return Colors.BAT_CRITICAL
    elif level < 50:
        return Colors.BAT_LOW
    else:
        return Colors.BAT_GOOD

# ─── Animated Badge ─────────────────────────────────────────────────────────
class AnimatedBadge(QLabel):
    """Battery badge with smooth color transitions via stylesheet."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Badge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._level = -1
        self._charging = False
    
    def set_state(self, level: int, charging: bool = False):
        if level == self._level and charging == self._charging:
            return
        self._level = level
        self._charging = charging
        
        # Update text
        if level < 0:
            self.setText("--%")
        else:
            self.setText(f"{level}%")
        
        # Update style via objectName
        self.setObjectName(battery_badge_style(level, charging))
        self.style().unpolish(self)
        self.style().polish(self)

# ─── Setup ──────────────────────────────────────────────────────────────────
def setup_theme(app):
    """Apply theme to application."""
    Fonts.setup()
    app.setStyleSheet(stylesheet())
    app.setFont(Fonts.regular(13))

# ─── Exports ────────────────────────────────────────────────────────────────
__all__ = [
    'Colors', 'Fonts', 'Space', 'Radius', 'Animations',
    'stylesheet', 'card', 'card_shadow', 'elevated_shadow', 'modal_shadow',
    'apply_shadow', 'accent_gradient', 'battery_gradient', 'surface_gradient',
    'ColorPicker', 'battery_badge_style', 'get_battery_color', 'AnimatedBadge',
    'setup_theme', 'Space', 'Radius',
]