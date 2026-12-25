"""Bundled fonts and SVG artwork."""
from pathlib import Path
import sys

import resvg_py
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QPixmap

ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
SVG = ASSETS / "svg"
ICONS = ASSETS / "icons"


def install_fonts():
    for name in ("Baloo2.ttf", "Nunito.ttf"):
        if QFontDatabase.addApplicationFont(str(FONTS / name)) < 0:
            raise RuntimeError(f"Không tải được font đi kèm: {name}")


def title_font(size: int = 15) -> QFont:
    f = QFont("Baloo 2", size)
    f.setWeight(QFont.Weight.ExtraBold)
    return f


def mark_pixmap() -> QPixmap:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100">
    <path d="M18 0H100V82L82 100H0V18Z" fill="#fff"/>
    <g fill="#E11D48"><path d="M12 28H23V46L37 28H50L33 50L50 72H37L23 54V72H12Z"/>
    <path d="M52 72V28H63L71 46L79 28H90V72H80V48L74 62H68L62 48V72Z"/></g></svg>"""
    png = resvg_py.svg_to_bytes(svg_string=svg, width=144, height=144)
    pixmap = QPixmap()
    pixmap.loadFromData(png, "PNG")
    return pixmap


def app_icon() -> QPixmap:
    return QPixmap(str(ICONS / "app.ico"))
