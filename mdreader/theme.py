from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from mdreader.models import AppSettings, ThemeMode

LIGHT = {
    "base": "#FAF9F6",
    "panel": "#FFFFFF",
    "code": "#F2F1ED",
    "text": "#1F2328",
    "secondary": "#5C6169",
    "accent": "#8A6E4B",
    "border": "#E3E0D8",
    "shadow": "rgba(0,0,0,0.06)",
    "selection": "#E9E0D2",
}
DARK = {
    "base": "#1C1D1F",
    "panel": "#232427",
    "code": "#2A2B2F",
    "text": "#E8E6E1",
    "secondary": "#A8ADB5",
    "accent": "#C9A227",
    "border": "#34363A",
    "shadow": "rgba(0,0,0,0.5)",
    "selection": "#49412B",
}


def relative_luminance(color: str) -> float:
    value = QColor(color)
    channels = []
    for component in (value.redF(), value.greenF(), value.blueF()):
        channels.append(component / 12.92 if component <= 0.04045 else ((component + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(first: str, second: str) -> float:
    high, low = sorted((relative_luminance(first), relative_luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def colors_for_mode(mode: str) -> dict[str, str]:
    dark = mode == ThemeMode.DARK.value
    if mode == ThemeMode.SYSTEM.value:
        try:
            from mdreader.windows_integration import system_uses_light_theme

            dark = not system_uses_light_theme()
        except Exception:
            dark = False
    return dict(DARK if dark else LIGHT)


def is_dark_colors(colors: dict[str, str]) -> bool:
    return colors["base"].lower() == DARK["base"].lower()


def apply_application_theme(app: QApplication, settings: AppSettings) -> dict[str, str]:
    colors = colors_for_mode(settings.theme_mode)
    palette = QPalette()
    role_colors = {
        QPalette.ColorRole.Window: colors["base"],
        QPalette.ColorRole.WindowText: colors["text"],
        QPalette.ColorRole.Base: colors["panel"],
        QPalette.ColorRole.AlternateBase: colors["code"],
        QPalette.ColorRole.Text: colors["text"],
        QPalette.ColorRole.Button: colors["panel"],
        QPalette.ColorRole.ButtonText: colors["text"],
        QPalette.ColorRole.ToolTipBase: colors["panel"],
        QPalette.ColorRole.ToolTipText: colors["text"],
        QPalette.ColorRole.Highlight: colors["accent"],
        QPalette.ColorRole.HighlightedText: colors["panel"],
        QPalette.ColorRole.PlaceholderText: colors["secondary"],
    }
    for role, color in role_colors.items():
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(colors["secondary"]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(colors["secondary"]))
    app.setPalette(palette)
    app.setStyleSheet(application_stylesheet(colors))
    return colors


def application_stylesheet(c: dict[str, str]) -> str:
    return f"""
QMainWindow, QDialog {{ background: {c['base']}; color: {c['text']}; }}
QMenuBar {{ background: {c['base']}; color: {c['text']}; border-bottom: 1px solid {c['border']}; }}
QMenuBar::item {{ padding: 5px 9px; background: transparent; }}
QMenuBar::item:selected {{ background: {c['code']}; }}
QMenu {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px; }}
QMenu::item {{ padding: 6px 26px 6px 10px; }}
QMenu::item:selected {{ background: {c['code']}; color: {c['text']}; }}
QToolBar {{ background: {c['base']}; border: 0; spacing: 3px; padding: 4px; }}
QToolButton, QPushButton {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; border-bottom-color: {c['secondary']}; padding: 5px 9px; min-height: 22px; }}
QToolButton:hover, QPushButton:hover {{ background: {c['code']}; }}
QToolButton:pressed, QPushButton:pressed {{ padding-top: 6px; padding-bottom: 4px; border-bottom-color: {c['border']}; background: {c['code']}; }}
QToolButton:checked, QPushButton:checked {{ background: {c['selection']}; border-color: {c['accent']}; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; background: {c['panel']}; }}
QTabBar::tab {{ background: {c['base']}; color: {c['secondary']}; border: 1px solid {c['border']}; border-bottom: 0; padding: 6px 12px; max-width: 220px; }}
QTabBar::tab:selected {{ background: {c['panel']}; color: {c['text']}; border-top: 2px solid {c['accent']}; }}
QPlainTextEdit, QTextBrowser {{ background: {c['panel']}; color: {c['text']}; border: 0; selection-background-color: {c['selection']}; selection-color: {c['text']}; }}
QComboBox, QSpinBox, QFontComboBox {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px 7px; min-height: 22px; }}
QComboBox:hover, QSpinBox:hover {{ border-color: {c['accent']}; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; color: {c['text']}; selection-background-color: {c['selection']}; border: 1px solid {c['border']}; }}
QStatusBar, QFrame#bottomBar {{ background: {c['base']}; border-top: 1px solid {c['border']}; color: {c['secondary']}; }}
QLabel {{ color: {c['text']}; background: transparent; }}
QLabel#secondaryLabel {{ color: {c['secondary']}; }}
QSplitter::handle {{ background: {c['border']}; width: 1px; }}
QScrollBar:vertical {{ background: {c['base']}; width: 12px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['border']}; min-height: 28px; margin: 2px; }}
QScrollBar::handle:vertical:hover {{ background: {c['secondary']}; }}
QScrollBar:horizontal {{ background: {c['base']}; height: 12px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; min-width: 28px; margin: 2px; }}
QScrollBar::handle:horizontal:hover {{ background: {c['secondary']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px; }}
"""


def preview_stylesheet(c: dict[str, str], body_font: str, code_font: str, font_size: int) -> str:
    code_size = max(10, font_size - 1)
    return f"""
body {{ background-color: {c['panel']}; color: {c['text']}; font-family: '{body_font}', 'Microsoft YaHei'; font-size: {font_size}pt; margin: 22px; line-height: 150%; }}
h1, h2, h3, h4, h5, h6 {{ color: {c['text']}; margin-top: 18px; margin-bottom: 9px; }}
h1 {{ font-size: {font_size + 12}pt; }} h2 {{ font-size: {font_size + 9}pt; }} h3 {{ font-size: {font_size + 6}pt; }}
h4 {{ font-size: {font_size + 3}pt; }} h5 {{ font-size: {font_size + 1}pt; }} h6 {{ font-size: {font_size}pt; color: {c['secondary']}; }}
p {{ margin-top: 5px; margin-bottom: 10px; }}
a {{ color: {c['accent']}; text-decoration: underline; }}
code {{ background-color: {c['code']}; color: {c['text']}; font-family: '{code_font}', 'Microsoft YaHei'; font-size: {code_size}pt; }}
pre {{ background-color: {c['code']}; color: {c['text']}; font-family: '{code_font}', 'Microsoft YaHei'; font-size: {code_size}pt; margin: 6px 0 12px 0; padding: 10px; white-space: pre-wrap; }}
blockquote {{ color: {c['secondary']}; border-left: 3px solid {c['accent']}; margin-left: 8px; padding-left: 12px; }}
table {{ background-color: {c['panel']}; border-color: {c['border']}; margin: 8px 0 14px 0; }}
th {{ background-color: {c['code']}; color: {c['text']}; padding: 6px; }}
td {{ color: {c['text']}; padding: 6px; }}
.code-label {{ color: {c['secondary']}; font-family: '{code_font}'; font-size: 10pt; margin-top: 8px; }}
.image-missing {{ color: {c['secondary']}; background-color: {c['code']}; }}
hr {{ color: {c['border']}; }}
"""
