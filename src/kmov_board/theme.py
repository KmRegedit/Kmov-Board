"""Consistent light Qt theme, independent of the Windows color scheme."""
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QColor, QPalette


def configure_qt():
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)


def apply_light_theme(app, stylesheet):
    app.setStyle("Fusion")
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):
        hints.setColorScheme(Qt.ColorScheme.Light)
    palette = QPalette()
    roles = {
        "Window": "#FFF7F8", "WindowText": "#222222", "Base": "#FFFFFF",
        "AlternateBase": "#FFF0F4", "Text": "#222222", "Button": "#FFF0F4",
        "ButtonText": "#222222", "BrightText": "#FFFFFF", "Highlight": "#E11D48",
        "HighlightedText": "#FFFFFF", "ToolTipBase": "#8A0A2B", "ToolTipText": "#FFFFFF",
        "PlaceholderText": "#775D69", "Link": "#8A0A2B",
    }
    for role, color in roles.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    for role in ("Text", "WindowText", "ButtonText"):
        palette.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor("#806B75"))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet)
