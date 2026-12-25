"""Render repeatable synthetic pen trajectories at 100% and 400%."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import math
from pathlib import Path
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QApplication

from kmov_board.assets import install_fonts
from kmov_board.brush import StrokeBuilder, outline, paint_stroke


def path(commands):
    p = QPainterPath()
    for c in commands:
        if c[0] == "M":
            p.moveTo(*c[1:])
        elif c[0] == "L":
            p.lineTo(*c[1:])
        else:
            p.cubicTo(*c[1:])
    return p


def translated(p, x, y):
    return QTransform.fromTranslate(x, y).map(p)


def phrase():
    # Separate pen lifts for letters, crossbar and Vietnamese diacritics.
    d = path([("M", 2, 0), ("L", 2, 24), ("C", 24, 25, 23, -1, 2, 0)])
    cross = path([("M", -2, 12), ("L", 10, 12)])
    e = path([("M", 0, 17), ("C", 18, 18, 17, 7, 8, 9),
              ("C", -2, 10, -3, 25, 12, 23)])
    hat = path([("M", 2, 6), ("L", 7, 2), ("L", 12, 6)])
    grave = path([("M", 4, -4), ("L", 8, 0)])
    s = path([("M", 13, 11), ("C", 4, 5, -3, 15, 5, 17),
              ("C", 21, 23, 4, 28, 0, 22)])
    o = path([("M", 7, 9), ("C", -3, 8, -4, 24, 6, 24),
              ("C", 17, 24, 19, 8, 7, 9)])
    acute = path([("M", 8, 0), ("L", 12, -4)])
    two = path([("M", 0, 5), ("C", 3, -3, 18, -2, 16, 6),
                ("C", 15, 12, 6, 18, 0, 24), ("L", 17, 24)])
    return [d, cross, translated(e, 24, 0), translated(hat, 24, 0),
            translated(grave, 24, 0), translated(s, 48, 0), translated(o, 65, 0),
            translated(hat, 65, 0), translated(acute, 65, 0), translated(two, 92, 0)]


def cases():
    circle = QPainterPath()
    circle.addEllipse(0, 0, 48, 48)
    h = path([("M", 0, 0), ("L", 0, 42), ("L", 0, 29),
              ("C", 5, 10, 23, 13, 22, 27), ("L", 22, 42)])
    g = path([("M", 23, 12), ("C", 7, 0, -5, 17, 2, 28),
              ("C", 8, 38, 23, 29, 23, 12), ("L", 22, 36),
              ("C", 21, 53, 4, 52, 1, 44)])
    zig = path([("M", 0, 38), ("L", 12, 0), ("L", 24, 38),
                ("L", 36, 0), ("L", 48, 38), ("L", 60, 0)])
    return [("Vòng tròn", [circle]), ("Chữ h", [h]), ("Chữ g", [g]),
            ("Zigzag", [zig]), ("Đề số 2 · viết nhanh", phrase())]


def simulate(p, zoom, fast):
    length = p.length()
    n = max(12, math.ceil(length*zoom/3))
    b = StrokeBuilder("Bút bi", "#222222", 1.6, 55, zoom)
    for i in range(n+1):
        q = p.pointAtPercent(p.percentAtLength(length*i/n))
        b.add(q.x(), q.y(), t=i*(.004 if fast else .008))
    return b.stroke()


def render(zoom, destination):
    rows = cases()
    row_h = int(66*zoom + 38)
    img = QImage(int(160*zoom+60), row_h*len(rows)+20, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setFont(QFont("Nunito", 12))
    for row, (name, paths) in enumerate(rows):
        y = row*row_h
        p.setPen(QColor("#8A0A2B"))
        p.drawText(18, y+20, f"{name} · {int(zoom*100)}%")
        p.save()
        p.translate(28, y+30+8*zoom)
        p.scale(zoom, zoom)
        for trajectory in paths:
            pen = QPen(QColor("#dfd8dc"), .45)
            p.setPen(pen)
            p.drawPath(trajectory)
            s = simulate(trajectory, zoom, row == 4)
            paint_stroke(p, s, outline(s))
        p.restore()
        p.setPen(QColor("#f0dbe3"))
        p.drawLine(0, y+row_h-1, img.width(), y+row_h-1)
    p.end()
    destination.mkdir(parents=True, exist_ok=True)
    img.save(str(destination / f"strokes_{int(zoom*100)}.png"))


if __name__ == "__main__":
    app = QApplication([])
    install_fonts()
    dest = Path(__file__).resolve().parent.parent / "verification"
    for z in (1, 4):
        render(z, dest)
