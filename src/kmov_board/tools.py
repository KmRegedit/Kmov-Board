"""Undoable document edits and stroke erasing."""
from __future__ import annotations

from dataclasses import replace
import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QTransform, QUndoCommand

from .brush import outline
from .document import Sample, Stroke, uid


class StrokeEdit(QUndoCommand):
    def __init__(self, canvas, page: int, removed: list[tuple[int, Stroke]],
                 added: list[tuple[int, Stroke]], label: str):
        super().__init__(label)
        self.canvas, self.page = canvas, page
        self.removed, self.added = removed, added

    def redo(self):
        self.canvas.edit_strokes(self.page, self.removed, self.added)

    def undo(self):
        self.canvas.edit_strokes(self.page, self.added, self.removed)


class AppliedStrokeEdit(StrokeEdit):
    """Record an already visible drag as one undoable edit."""
    def __init__(self, canvas, page, removed, added, label):
        super().__init__(canvas, page, removed, added, label)
        self.first = True

    def redo(self):
        if self.first:
            self.first = False
        else:
            super().redo()


class ItemsEdit(QUndoCommand):
    def __init__(self, canvas, page, items, label="Sửa đối tượng"):
        super().__init__(label)
        self.canvas, self.page = canvas, page
        self.before = list(canvas.doc.pages[page].items)
        self.after = list(items)

    def apply(self, items):
        self.canvas.doc.pages[self.page].items = list(items)
        self.canvas.document_changed()
        if self.page == self.canvas.page_index:
            self.canvas.update()
            self.canvas.itemSelected.emit()

    def redo(self):
        self.apply(self.after)

    def undo(self):
        self.apply(self.before)


class PagesEdit(QUndoCommand):
    def __init__(self, canvas, pages, selected, label="Sửa trang", infinite=None):
        super().__init__(label)
        self.canvas = canvas
        self.before, self.old_index = list(canvas.doc.pages), canvas.page_index
        self.after, self.new_index = list(pages), selected
        self.old_infinite = canvas.doc.infinite
        self.new_infinite = self.old_infinite if infinite is None else infinite

    def apply(self, pages, index, infinite):
        self.canvas.cancel_input()
        self.canvas.doc.pages = list(pages)
        self.canvas.doc.infinite = infinite
        self.canvas.set_page(max(0, min(index, len(pages)-1)))
        self.canvas.document_changed()

    def redo(self):
        self.apply(self.after, self.new_index, self.new_infinite)

    def undo(self):
        self.apply(self.before, self.old_index, self.old_infinite)


class BackgroundEdit(QUndoCommand):
    def __init__(self, canvas, page: int, background: str):
        super().__init__("Đổi nền")
        self.canvas, self.page = canvas, page
        self.old = canvas.doc.pages[page].background
        self.new = background

    def apply(self, value):
        self.canvas.doc.pages[self.page].background = value
        self.canvas.document_changed()
        self.canvas.update()

    def redo(self):
        self.apply(self.new)

    def undo(self):
        self.apply(self.old)


class PageEdit(QUndoCommand):
    def __init__(self, canvas, index: int, page):
        super().__init__("Thêm trang")
        self.canvas, self.index, self.page = canvas, index, page

    def redo(self):
        self.canvas.doc.pages.insert(self.index, self.page)
        self.canvas.set_page(self.index)
        self.canvas.document_changed()

    def undo(self):
        self.canvas.doc.pages.pop(self.index)
        self.canvas.set_page(min(self.index, len(self.canvas.doc.pages)-1))
        self.canvas.document_changed()


def eraser_path(trail: list[tuple[float, float]], radius: float) -> QPainterPath:
    path = QPainterPath()
    if not trail or radius <= 0:
        return path
    if len(trail) == 1 or all(math.dist(trail[0], p) < 1e-9 for p in trail[1:]):
        path.addEllipse(QPointF(*trail[0]), radius, radius)
        return path
    center = QPainterPath(QPointF(*trail[0]))
    for x, y in trail[1:]:
        center.lineTo(x, y)
    stroker = QPainterPathStroker()
    stroker.setWidth(radius*2)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    path = stroker.createStroke(center)
    path.setFillRule(Qt.FillRule.WindingFill)
    return path


def split_regions(path: QPainterPath):
    """Group each filled component with its holes, keeping disconnected pieces separate."""
    polygons = [p for p in path.simplified().toSubpathPolygons() if len(p) >= 3]
    rings = []
    for poly in polygons:
        ring = QPainterPath()
        ring.addPolygon(poly)
        ring.closeSubpath()
        bounds = ring.boundingRect()
        rings.append((poly, ring, bounds, bounds.width() * bounds.height()))
    parents = []
    for i, (poly, _, bounds, size) in enumerate(rings):
        point = poly[0]
        enclosing = [j for j, (_, ring, outer, area) in enumerate(rings)
                     if j != i and area > size and outer.contains(bounds) and ring.contains(point)]
        parents.append(min(enclosing, key=lambda j: rings[j][3]) if enclosing else None)
    def depth(i):
        count = 0
        while parents[i] is not None:
            i = parents[i]
            count += 1
        return count
    groups = {i: [rings[i][0]] for i in range(len(rings)) if depth(i) % 2 == 0}
    for i, parent in enumerate(parents):
        if depth(i) % 2 and parent in groups:
            groups[parent].append(rings[i][0])
    return groups.values()


def erase_strokes(strokes: list[tuple[int, Stroke]], trail: list[tuple[float, float]],
                  radius: float, whole: bool, path_for=outline, render_scale=1.0):
    cut = eraser_path(trail, radius)
    if cut.isEmpty():
        return [], []
    # Boolean operations at screen resolution keep round edges smooth at high zoom.
    scale = max(1.0, render_scale)
    up = QTransform.fromScale(scale, scale)
    cut_scaled = up.map(cut)
    removed, replacements = [], []
    for index, stroke in sorted(strokes, key=lambda item: item[0]):
        original = path_for(stroke)
        if not original.boundingRect().intersects(cut.boundingRect()) or not original.intersects(cut):
            continue
        removed.append((index, stroke))
        if whole:
            continue
        remaining = up.map(original).subtracted(cut_scaled)
        pieces = []
        for region in split_regions(remaining):
            contours = tuple(tuple((p.x()/scale, p.y()/scale) for p in polygon)
                             for polygon in region)
            if not contours:
                continue
            x, y = contours[0][0]
            pieces.append(replace(stroke, id=uid(), samples=(Sample(x, y, 0),), contours=contours))
        replacements.append((index, pieces))
    removed_indices = [i for i, _ in removed]
    added, shift = [], 0
    for original_index, pieces in replacements:
        position = original_index - sum(i < original_index for i in removed_indices) + shift
        for piece in pieces:
            added.append((position, piece))
            position += 1
        shift += len(pieces)
    return removed, added
