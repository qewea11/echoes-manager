"""Dark Minecraft-inspired Qt 6 QSS stylesheet and color palette."""

PALETTE = {
    "bg_deep": "#0f1117",
    "bg_card": "#171a23",
    "bg_elevated": "#1e222e",
    "border": "#2b3142",
    "border_hover": "#3d465e",
    "text": "#eef1f7",
    "text_muted": "#9aa4b8",
    "accent": "#f5a623",
    "accent_hover": "#ffb840",
    "accent_pressed": "#d98e14",
    "success": "#3ecf8e",
    "danger": "#ef5350",
    "warning": "#f5b041",
}

DARK_QSS = f"""
QWidget {{
    background-color: {PALETTE["bg_deep"]};
    color: {PALETTE["text"]};
    font-family: "Inter", "Segoe UI", "Noto Sans", "Ubuntu", sans-serif;
    font-size: 13px;
}}

QLabel, QCheckBox {{
    background-color: transparent;
    border: none;
}}

QMainWindow {{
    background-color: {PALETTE["bg_deep"]};
}}

QLabel#headerTitle {{
    font-size: 20px;
    font-weight: 700;
    color: {PALETTE["text"]};
    letter-spacing: 0.4px;
}}

QLabel#headerSubtitle {{
    font-size: 12px;
    color: {PALETTE["accent"]};
    font-weight: 600;
}}

QLabel#sectionTitle {{
    font-size: 14px;
    font-weight: 700;
    color: {PALETTE["text"]};
}}

QLabel#mutedLabel {{
    color: {PALETTE["text_muted"]};
    font-size: 12px;
}}

QFrame#headerBar {{
    background-color: {PALETTE["bg_card"]};
    border-bottom: 1px solid {PALETTE["border"]};
}}

QFrame#card {{
    background-color: {PALETTE["bg_card"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 10px;
}}

QFrame#card:hover {{
    border-color: {PALETTE["border_hover"]};
}}

QFrame#presetCard {{
    background-color: {PALETTE["bg_elevated"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 10px;
}}

QFrame#presetCard:hover {{
    border-color: {PALETTE["accent"]};
}}

QFrame#modCard {{
    background-color: {PALETTE["bg_elevated"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 8px;
}}

QFrame#modCard:hover {{
    border-color: {PALETTE["border_hover"]};
}}

QTabWidget::pane {{
    border: none;
    background-color: {PALETTE["bg_deep"]};
}}

QTabBar::tab {{
    background-color: {PALETTE["bg_card"]};
    color: {PALETTE["text_muted"]};
    padding: 10px 18px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    border: 1px solid {PALETTE["border"]};
    border-bottom: none;
    font-weight: 600;
}}

QTabBar::tab:hover {{
    color: {PALETTE["text"]};
    background-color: {PALETTE["bg_elevated"]};
}}

QTabBar::tab:selected {{
    background-color: {PALETTE["bg_deep"]};
    color: {PALETTE["accent"]};
    border-top: 2px solid {PALETTE["accent"]};
}}

QPushButton {{
    background-color: {PALETTE["bg_elevated"]};
    color: {PALETTE["text"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 7px;
    padding: 6px 14px;
    min-height: 20px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: #252b3b;
    border-color: {PALETTE["border_hover"]};
}}

QPushButton:pressed {{
    background-color: #191d28;
}}

QPushButton:disabled {{
    color: #5c657a;
    border-color: #222736;
    background-color: #141720;
}}

QPushButton#primaryBtn {{
    background-color: {PALETTE["accent"]};
    color: #0f1117;
    border: 1px solid {PALETTE["accent"]};
    font-weight: 700;
}}

QPushButton#primaryBtn:hover {{
    background-color: {PALETTE["accent_hover"]};
    border-color: {PALETTE["accent_hover"]};
}}

QPushButton#primaryBtn:pressed {{
    background-color: {PALETTE["accent_pressed"]};
}}

QPushButton#primaryBtn:disabled {{
    background-color: #141720;
    color: #7d879c;
    border: 1px solid #2b3244;
    font-weight: 600;
}}

QToolTip {{
    background-color: {PALETTE["bg_card"]};
    color: {PALETTE["text"]};
    border: 1px solid {PALETTE["accent"]};
    border-radius: 5px;
    padding: 5px 8px;
    font-size: 12px;
}}

QMenu {{
    background-color: {PALETTE["bg_card"]};
    color: {PALETTE["text"]};
    border: 1px solid {PALETTE["border_hover"]};
    border-radius: 8px;
    padding: 4px;
}}

QMenu::item {{
    padding: 7px 16px;
    border-radius: 5px;
}}

QMenu::item:selected {{
    background-color: {PALETTE["accent"]};
    color: #0f1117;
    font-weight: 600;
}}

QMenu::item:disabled {{
    color: #5c657a;
}}

QMenu::separator {{
    height: 1px;
    background-color: {PALETTE["border"]};
    margin: 4px 8px;
}}

QPushButton#successBtn {{
    background-color: {PALETTE["success"]};
    color: #0b1410;
    border: 1px solid {PALETTE["success"]};
    font-weight: 700;
}}

QPushButton#successBtn:hover {{
    background-color: #52e0a0;
}}

QPushButton#dangerBtn {{
    background-color: transparent;
    color: {PALETTE["danger"]};
    border: 1px solid {PALETTE["danger"]};
}}

QPushButton#dangerBtn:hover {{
    background-color: rgba(239, 83, 80, 0.14);
}}

QLineEdit, QComboBox, QPlainTextEdit {{
    background-color: {PALETTE["bg_deep"]};
    color: {PALETTE["text"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 7px;
    padding: 5px 10px;
    min-height: 22px;
    selection-background-color: {PALETTE["accent"]};
    selection-color: #0f1117;
}}

QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{
    border-color: {PALETTE["accent"]};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {PALETTE["bg_elevated"]};
    color: {PALETTE["text"]};
    border: 1px solid {PALETTE["border"]};
    selection-background-color: {PALETTE["accent"]};
    selection-color: #0f1117;
}}

QProgressBar {{
    background-color: {PALETTE["bg_deep"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 6px;
    text-align: center;
    height: 16px;
    font-size: 11px;
    font-weight: 600;
}}

QProgressBar::chunk {{
    background-color: {PALETTE["accent"]};
    border-radius: 5px;
}}

QSlider::groove:horizontal {{
    height: 6px;
    background-color: {PALETTE["bg_deep"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background-color: {PALETTE["accent"]};
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 8px;
    background-color: {PALETTE["accent"]};
    border: 2px solid {PALETTE["text"]};
}}

QCheckBox {{
    spacing: 8px;
    color: {PALETTE["text"]};
}}

QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid {PALETTE["border_hover"]};
    background-color: {PALETTE["bg_deep"]};
}}

QCheckBox::indicator:checked {{
    background-color: {PALETTE["success"]};
    border-color: {PALETTE["success"]};
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background-color: {PALETTE["bg_deep"]};
    width: 9px;
    margin: 2px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical {{
    background-color: {PALETTE["border_hover"]};
    min-height: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {PALETTE["accent"]};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QStatusBar {{
    background-color: {PALETTE["bg_card"]};
    color: {PALETTE["text_muted"]};
    border-top: 1px solid {PALETTE["border"]};
    font-size: 12px;
}}
"""
