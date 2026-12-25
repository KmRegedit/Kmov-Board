"""Viewport, input handling and spatially indexed ink rendering."""
from __future__ import annotations

import math
import time
from collections import OrderedDict, deque
from enum import Enum, auto
from dataclasses import replace
from functools import lru_cache

from PySide6.QtCore import QElapsedTimer, QEvent, QLineF, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from .brush import StrokeBuilder, outline, paint_stroke, _outline_single, _stable_chunk
from .document import BoardItem, BoardDocument, Stroke, uid
from .tools import AppliedStrokeEdit, ItemsEdit, StrokeEdit, erase_strokes
from .media import PdfCache, image_for_item, pdf_region
from .geometry import ink_shape, item_size, shape_paths
from .selection import Selection
from .ruler import RulerGuide


class Interaction(Enum):
    IDLE = auto()
    DRAW = auto()
    ERASE = auto()
    PAN = auto()
    ITEM = auto()
    SHAPE = auto()
    SELECT = auto()
    LASER = auto()
    GUIDE = auto()


@lru_cache(maxsize=128)
def ink_pen(color, width):
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def straight_line(stroke):
    if stroke.contours or stroke.brush != "Bút bi" or not stroke.samples:
        return None
    a, b = stroke.samples[0], stroke.samples[-1]
    dx, dy = b.x-a.x, b.y-a.y
    length2 = dx*dx+dy*dy
    if length2 < 1e-12:
        return QLineF(a.x, a.y, b.x, b.y) if all(
            abs(p.x-a.x)+abs(p.y-a.y) < 1e-9 for p in stroke.samples) else None
    last = 0.0
    for p in stroke.samples:
        position = ((p.x-a.x)*dx+(p.y-a.y)*dy)/length2
        if position < last or abs((p.x-a.x)*dy-(p.y-a.y)*dx) > 1e-7*length2:
            return None
        last = position
    return QLineF(a.x, a.y, b.x, b.y)


def stroke_bounds(s: Stroke) -> QRectF:
    if s.contours:
        points = [p for contour in s.contours for p in contour]
        if not points:
            return QRectF()
        xs, ys = zip(*points)
        return QRectF(min(xs)-3, min(ys)-3, max(xs)-min(xs)+6, max(ys)-min(ys)+6)
    if not s.samples:
        return QRectF()
    xs, ys = [p.x for p in s.samples], [p.y for p in s.samples]
    pad = s.width * 2 + 4
    return QRectF(min(xs)-pad, min(ys)-pad, max(xs)-min(xs)+2*pad, max(ys)-min(ys)+2*pad)


class InkIndex:
    CELL = 256

    def __init__(self, strokes=()):
        self.cells: dict[tuple[int, int], set[str]] = {}
        self.bounds: dict[str, QRectF] = {}
        self.keys: dict[str, list[tuple[int, int]]] = {}
        self.strokes: dict[str, Stroke] = {}
        self.order: dict[str, int] = {}
        self.paths: dict[str, QPainterPath] = {}
        self.lines = {}
        self.path_scale = 1.0
        for i, s in enumerate(strokes):
            self.add(s, i)

    def add(self, s: Stroke, order: int):
        b = stroke_bounds(s)
        self.bounds[s.id], self.strokes[s.id], self.order[s.id] = b, s, order
        line = straight_line(s)
        if line is not None:
            self.lines[s.id] = line
        x0, x1 = math.floor(b.left()/self.CELL), math.floor(b.right()/self.CELL)
        y0, y1 = math.floor(b.top()/self.CELL), math.floor(b.bottom()/self.CELL)
        keys = [] if (x1-x0+1)*(y1-y0+1) > 4096 else [
            (x, y) for x in range(x0, x1+1) for y in range(y0, y1+1)]
        self.keys[s.id] = keys
        if not keys:
            self.cells.setdefault((2**40, 2**40), set()).add(s.id)
        for key in keys:
            self.cells.setdefault(key, set()).add(s.id)

    def remove(self, sid: str):
        keys = self.keys.pop(sid, [])
        for key in keys or [(2**40, 2**40)]:
            bucket = self.cells.get(key)
            if bucket is not None:
                bucket.discard(sid)
                if not bucket:
                    self.cells.pop(key, None)
        for mapping in (self.bounds, self.strokes, self.order, self.paths, self.lines):
            mapping.pop(sid, None)

    def query(self, rect: QRectF) -> list[Stroke]:
        x0, x1 = math.floor(rect.left()/self.CELL), math.floor(rect.right()/self.CELL)
        y0, y1 = math.floor(rect.top()/self.CELL), math.floor(rect.bottom()/self.CELL)
        ids = set(self.cells.get((2**40, 2**40), ()))
        if (x1-x0+1)*(y1-y0+1) > 10000:
            ids.update(self.strokes)
        else:
            for x in range(x0, x1+1):
                for y in range(y0, y1+1):
                    ids.update(self.cells.get((x, y), ()))
        return [self.strokes[sid] for sid in sorted(
            (sid for sid in ids if self.bounds[sid].intersects(rect)), key=self.order.__getitem__)]

    def path(self, s: Stroke) -> QPainterPath:
        if s.id not in self.paths:
            if len(self.paths) > 20000:
                self.paths.clear()
            self.paths[s.id] = outline(s, self.path_scale)
        return self.paths[s.id]

    def set_path_scale(self, scale: float):
        if abs(scale-self.path_scale) > 1e-8:
            self.path_scale = scale
            self.paths.clear()

    def paint(self, painter, stroke):
        line = self.lines.get(stroke.id)
        if line is None:
            paint_stroke(painter, stroke, self.path(stroke))
        else:
            painter.setPen(ink_pen(stroke.color, stroke.width))
            if line.isNull():
                painter.drawPoint(line.p1())
            else:
                painter.drawLine(line)


class BoardCanvas(QWidget):
    modelChanged = Signal()
    viewChanged = Signal(float)
    pageChanged = Signal(int)
    pointerStatus = Signal(str)
    filesDropped = Signal(object)
    textRequested = Signal(object)
    itemSelected = Signal()

    def __init__(self, doc: BoardDocument, undo_stack, parent=None):
        super().__init__(parent)
        self.doc, self.undo_stack = doc, undo_stack
        self.page_index = 0
        self.index = InkIndex(doc.pages[0].strokes)
        self.tiles = OrderedDict()
        self.tile_jobs = {}
        self.tile_dirty = {}
        self.tile_pending = False
        self.tile_bytes = 0
        self.tile_scale = 0.0
        self.tile_size = 0
        self.live_overlay_id = None
        self.zoom = 1.0
        self.pan = QPointF(40, 40)
        self.tool, self.brush, self.color = "pen", "Bút bi", "#222222"
        self.brush_width, self.smooth, self.eraser_radius, self.whole_erase = 2.6, 55, 9.0, False
        self.builder: StrokeBuilder | None = None
        self.preview_path = QPainterPath()
        self.preview_stroke: Stroke | None = None
        self.preview_count = -1
        self.live_chunks = []
        self.live_scale = 0.0
        self.erase_before: list[Stroke] | None = None
        self.erase_last: QPointF | None = None
        self.eraser_tip = False
        self.cursor_world = QPointF()
        self.cursor_inside = False
        self.space = False
        self.pan_last: QPointF | None = None
        self.touch_gesture = False
        self.touch_pair: tuple[QPointF, float] | None = None
        self.tablet_active = False
        self.interaction = Interaction.IDLE
        self.selected_item = None
        self.item_drag = None
        self.item_preview = None
        self.item_images = {}
        self.selection = Selection(self)
        self.shape_kind = "line"
        self.shape_start = self.shape_end = None
        self.shape_table = None
        self.ruler = RulerGuide()
        self.guide_edge = None
        self.laser_points = deque()
        self.laser_timer = QTimer(self)
        self.laser_timer.setInterval(30)
        self.laser_timer.timeout.connect(self._fade_laser)
        self.pdf_cache = PdfCache(self)
        self.pdf_cache.changed.connect(self.update)
        self._dirty: QRectF | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._flush)
        self._warm_timer = QTimer(self)
        self._warm_timer.setSingleShot(True)
        self._warm_timer.timeout.connect(self._warm_paths)
        self._warm_ids = []
        self._zooming = False
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setSingleShot(True)
        self._zoom_timer.timeout.connect(self._settle_zoom)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, True)
        QApplication.instance().installEventFilter(self)
        self.setMinimumSize(280, 220)

    @property
    def page(self):
        return self.doc.pages[self.page_index]

    def document_changed(self):
        self.modelChanged.emit()

    def set_document(self, doc):
        self.cancel_input()
        self.selection.clear()
        self.ruler.visible = False
        self.undo_stack.clear()
        view = doc.view or {}
        self.doc = doc
        self.selected_item = None
        self.item_images.clear()
        self.pdf_cache.clear()
        self.page_index = min(max(int(view.get("page", 0)), 0), len(doc.pages)-1)
        self.index = InkIndex(self.page.strokes)
        self.live_overlay_id = None
        self.clear_tiles()
        self.fit_page()
        if view:
            self.zoom = max(.1, min(8, float(view["zoom"])))
            self.pan = QPointF(float(view["pan_x"]), float(view["pan_y"]))
            self.viewChanged.emit(self.zoom)
        self.pageChanged.emit(self.page_index)
        self._queue_warm_paths()
        self.update()

    def snapshot_document(self):
        snap = self.doc.snapshot()
        snap.view = dict(page=self.page_index, zoom=self.zoom,
                         pan_x=self.pan.x(), pan_y=self.pan.y())
        return snap

    def set_page(self, index: int):
        if not 0 <= index < len(self.doc.pages):
            return
        self.cancel_input()
        self.selection.clear()
        self.page_index = index
        self.selected_item = None
        self.itemSelected.emit()
        self.index = InkIndex(self.page.strokes)
        self.live_overlay_id = None
        self.clear_tiles()
        self.fit_page()
        self.pageChanged.emit(index)
        self._queue_warm_paths()
        self.update()

    def _queue_warm_paths(self):
        self._warm_timer.stop()
        self._warm_ids = list(self.index.strokes)
        self.index.set_path_scale(self.zoom*self.devicePixelRatioF())
        if self._warm_ids:
            self._warm_timer.start(0)

    def _warm_paths(self):
        if self.interaction != Interaction.IDLE:
            self._warm_timer.start(100)
            return
        timer = QElapsedTimer()
        timer.start()
        while self._warm_ids and timer.elapsed() < 4:
            sid = self._warm_ids.pop()
            stroke = self.index.strokes.get(sid)
            if stroke is not None and sid not in self.index.lines:
                self.index.path(stroke)
        if self._warm_ids:
            self._warm_timer.start(0)

    def edit_strokes(self, page: int, removed, added, dirty_region: QRectF | None = None):
        if page == self.page_index:
            self._demote_overlay()
        strokes = self.doc.pages[page].strokes
        ids = {s.id for _, s in removed}
        if ids:
            strokes[:] = [s for s in strokes if s.id not in ids]
        for i, s in sorted(added, key=lambda item: item[0]):
            strokes.insert(min(i, len(strokes)), s)
        if page == self.page_index:
            # Appending ink is the common case; avoid rebuilding the spatial index.
            if not removed and len(added) == 1 and added[0][0] == len(strokes)-1:
                self.index.add(added[0][1], len(strokes)-1)
            else:
                for _, s in removed:
                    self.index.remove(s.id)
                for _, s in added:
                    self.index.add(s, 0)
                self.index.order = {s.id: i for i, s in enumerate(strokes)}
            dirty = QRectF()
            if dirty_region is not None:
                dirty = dirty_region
                self.invalidate_tiles(dirty)
            else:
                for _, s in removed + added:
                    b = stroke_bounds(s)
                    dirty = b if dirty.isEmpty() else dirty.united(b)
                    self.invalidate_tiles(b)
            if not dirty.isEmpty():
                self._invalidate(dirty)
        if dirty_region is None:
            self.document_changed()

    def fit_page(self):
        self._zoom_timer.stop()
        self._zooming = False
        self.clear_tiles()
        if self.doc.infinite:
            self.zoom = 1.0
            self.pan = QPointF(self.width()/2, self.height()/3)
        else:
            self.zoom = max(.1, min(1.0, (self.width()-48)/self.page.width,
                                    (self.height()-48)/self.page.height))
            self.pan = QPointF((self.width()-self.page.width*self.zoom)/2,
                               (self.height()-self.page.height*self.zoom)/2)
        self.viewChanged.emit(self.zoom)
        self.index.set_path_scale(self.zoom*self.devicePixelRatioF())
        self.update()

    def to_world(self, p: QPointF) -> QPointF:
        return QPointF((p.x()-self.pan.x())/self.zoom, (p.y()-self.pan.y())/self.zoom)

    def to_screen(self, r: QRectF) -> QRectF:
        return QRectF(r.x()*self.zoom+self.pan.x(), r.y()*self.zoom+self.pan.y(),
                      r.width()*self.zoom, r.height()*self.zoom)

    def zoom_at(self, zoom: float, anchor: QPointF | None = None):
        anchor = anchor or QPointF(self.width()/2, self.height()/2)
        world = self.to_world(anchor)
        new_zoom = max(.1, min(8.0, zoom))
        changed = abs(new_zoom-self.zoom) > 1e-8
        self.zoom = new_zoom
        self.pan = QPointF(anchor.x()-world.x()*self.zoom, anchor.y()-world.y()*self.zoom)
        if changed:
            self._zooming = True
            self._zoom_timer.start(150)
        self.viewChanged.emit(self.zoom)
        self.update()

    def _settle_zoom(self):
        self._zooming = False
        self.clear_tiles()
        self.index.set_path_scale(self.zoom*self.devicePixelRatioF())
        self.update()

    def _flush(self):
        if self._dirty is not None:
            self.update(self._dirty.toAlignedRect())
            self._dirty = None

    def _invalidate(self, r: QRectF):
        r = self.to_screen(r).adjusted(-4, -4, 4, 4)
        self._dirty = r if self._dirty is None else self._dirty.united(r)
        if not self._timer.isActive():
            self._timer.start(16)

    def _mark_preview(self):
        self.preview_count = -1
        if self.builder and self.builder.samples:
            pts = self.builder.samples[-4:]
            pad = self.brush_width*3 + 8/self.zoom
            xs, ys = [p.x for p in pts], [p.y for p in pts]
            self._invalidate(QRectF(min(xs)-pad, min(ys)-pad, max(xs)-min(xs)+2*pad, max(ys)-min(ys)+2*pad))

    def _live_ink_path(self, visible=None):
        """Build each completed spline chunk once; only retessellate the live tail."""
        builder = self.builder
        scale = max(builder.scale, self.zoom*self.devicePixelRatioF())
        if self.live_scale != scale:
            self.live_chunks.clear()
            self.live_scale = scale
        samples = builder.samples
        while len(samples) >= len(self.live_chunks)*64+69:
            start = len(self.live_chunks)*64
            chunk = tuple(samples[max(0,start-4):start+69])
            path = _stable_chunk(chunk, builder.brush, builder.width, builder.scale, scale)
            self.live_chunks.append((path.boundingRect(), path))
        result = QPainterPath()
        result.setFillRule(Qt.FillRule.WindingFill)
        for bounds, path in self.live_chunks:
            if visible is None or bounds.intersects(visible):
                result.addPath(path)
        start = len(self.live_chunks)*64
        chunk = tuple(samples[max(0,start-4):])
        if chunk:
            from .document import Stroke
            stroke = Stroke("preview", builder.brush, builder.color, builder.width,
                            builder.smooth, chunk, builder.scale)
            result.addPath(_outline_single(stroke, scale))
        return result

    def cancel_input(self):
        if self.interaction == Interaction.SELECT:
            self.selection.cancel()
            self.interaction = Interaction.IDLE
        if self.interaction == Interaction.SHAPE:
            self.shape_start = self.shape_end = None
            self.interaction = Interaction.IDLE
        if self.interaction == Interaction.LASER:
            self.interaction = Interaction.IDLE
        if self.interaction == Interaction.GUIDE:
            self.ruler.drag = None
            self.interaction = Interaction.IDLE
        # Commit visible ink and erasures before resetting a lost gesture.
        self._end()
        self.preview_stroke = None
        self.preview_count = -1
        self.live_chunks.clear()
        self.live_scale = 0
        self.pan_last = None
        self.space = self.tablet_active = self.eraser_tip = False
        self.touch_gesture, self.touch_pair = False, None
        self.interaction = Interaction.IDLE
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def clear_tiles(self):
        self.tiles.clear()
        self.tile_jobs.clear()
        self.tile_dirty.clear()
        self.tile_pending = False
        self.tile_bytes = 0
        self.tile_scale = 0.0
        self.tile_size = 0

    def _demote_overlay(self):
        sid = self.live_overlay_id
        if sid and sid in self.index.bounds:
            b = self.index.bounds[sid]
            self.invalidate_tiles(b)
            self._invalidate(b)
        self.live_overlay_id = None

    def invalidate_tiles(self, bounds: QRectF):
        size = self.tile_size or InkIndex.CELL
        x0, x1 = math.floor(bounds.left()/size), math.floor(bounds.right()/size)
        y0, y1 = math.floor(bounds.top()/size), math.floor(bounds.bottom()/size)
        if (x1-x0+1)*(y1-y0+1) > 10000:
            self.clear_tiles()
            return
        for key in list(self.tiles):
            if x0 <= key[0] <= x1 and y0 <= key[1] <= y1:
                if key in self.tile_jobs:
                    self.tile_jobs.pop(key, None)
                    self.tile_bytes -= self.tiles.pop(key).sizeInBytes()
                    self.tile_dirty.pop(key, None)
                else:
                    old = self.tile_dirty.get(key)
                    self.tile_dirty[key] = bounds if old is None else old.united(bounds)

    def _tile_painter(self, tile, tx, ty, scale, pad):
        painter = QPainter(tile)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(pad, pad)
        painter.scale(scale, scale)
        painter.translate(-tx*self.tile_size, -ty*self.tile_size)
        return painter

    def _patch_tile(self, tile, key, dirty, scale, pad):
        tx, ty = key
        bounds = QRectF(tx*self.tile_size, ty*self.tile_size, self.tile_size, self.tile_size)
        dirty = dirty.adjusted(-pad/scale, -pad/scale, pad/scale, pad/scale)
        dirty = dirty.intersected(bounds.adjusted(-pad/scale, -pad/scale, pad/scale, pad/scale))
        if dirty.isEmpty():
            return
        painter = self._tile_painter(tile, tx, ty, scale, pad)
        try:
            painter.setClipRect(dirty)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(dirty, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            for stroke in self.index.query(dirty):
                if stroke.id != self.live_overlay_id and stroke.id not in self.selection.hidden:
                    self.index.paint(painter, stroke)
        finally:
            painter.end()

    def _paint_ink(self, painter: QPainter, area: QRectF):
        # Cached transparent tiles keep pan and incremental drawing inexpensive.
        self.tile_pending = False
        pad = 2
        actual_scale = self.zoom * self.devicePixelRatioF()
        # Avoid traversing thousands of tiny old tiles after a large zoom-out.
        if self.tile_scale and not .25 <= actual_scale/self.tile_scale <= 4:
            self.clear_tiles()
        if not self.tile_scale:
            self.tile_scale = actual_scale
            self.tile_size = min(InkIndex.CELL, max(16, 2**math.floor(math.log2(512/actual_scale))))
        size = self.tile_size
        scale = self.tile_scale
        if not self._zooming:
            self.index.set_path_scale(scale)
        x0, x1 = math.floor(area.left()/size), math.floor(area.right()/size)
        y0, y1 = math.floor(area.top()/size), math.floor(area.bottom()/size)
        giants = bool(self.index.cells.get((2**40, 2**40)))
        budget = QElapsedTimer()
        budget.start()
        pending = QRectF()
        for tx in range(x0, x1+1):
            for ty in range(y0, y1+1):
                key = (tx, ty)
                if size == InkIndex.CELL and key not in self.index.cells and not giants:
                    continue
                tile = self.tiles.get(key)
                bounds = QRectF(tx*size, ty*size, size, size)
                if tile is None:
                    if budget.elapsed() >= 6:
                        pending = bounds if pending.isEmpty() else pending.united(bounds)
                        continue
                    strokes = self.index.query(bounds.adjusted(-pad/scale,-pad/scale,pad/scale,pad/scale))
                    if not strokes:
                        continue
                    pixels = math.ceil(size*scale) + pad*2
                    tile = QImage(pixels, pixels, QImage.Format.Format_ARGB32_Premultiplied)
                    tile.fill(Qt.GlobalColor.transparent)
                    self.tiles[key] = tile
                    self.tile_bytes += tile.sizeInBytes()
                    self.tile_jobs[key] = [strokes, 0]
                    while self.tile_bytes > 128*1024*1024 and len(self.tiles) > 1:
                        old_key, old = self.tiles.popitem(last=False)
                        self.tile_bytes -= old.sizeInBytes()
                        self.tile_jobs.pop(old_key, None)
                        self.tile_dirty.pop(old_key, None)
                else:
                    self.tiles.move_to_end(key)
                dirty = self.tile_dirty.pop(key, None)
                if dirty is not None:
                    self._patch_tile(tile, key, dirty, scale, pad)
                job = self.tile_jobs.get(key)
                if job is not None and budget.elapsed() < 6:
                    strokes, pos = job
                    tp = self._tile_painter(tile, tx, ty, scale, pad)
                    try:
                        while pos < len(strokes):
                            stroke = strokes[pos]
                            if stroke.id != self.live_overlay_id and stroke.id not in self.selection.hidden:
                                self.index.paint(tp, stroke)
                            pos += 1
                            if pos % 8 == 0 and budget.elapsed() >= 6:
                                break
                    finally:
                        tp.end()
                    job[1] = pos
                    if pos == len(strokes):
                        self.tile_jobs.pop(key, None)
                if key in self.tile_jobs:
                    pending = bounds if pending.isEmpty() else pending.united(bounds)
                span = size*scale
                painter.drawImage(QRectF(tx*size, ty*size, size, size), tile,
                                  QRectF(pad, pad, span, span))
        self.tile_pending = not pending.isEmpty()
        if self.tile_pending:
            self._invalidate(pending)

    def _inside_page(self, p: QPointF) -> bool:
        return self.doc.infinite or QRectF(0, 0, self.page.width, self.page.height).contains(p)

    def _start(self, pos: QPointF, pressure=None, tx=0, ty=0, eraser=False):
        if self.interaction != Interaction.IDLE:
            self._end()
        if self.space:
            self.pan_last = pos
            self.interaction = Interaction.PAN
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        p = self.to_world(pos)
        if not self._inside_page(p):
            return
        self._demote_overlay()
        self.cursor_world = p
        self.cursor_inside = True
        self.eraser_tip = eraser
        if not eraser and self.tool == "guide":
            if self.ruler.start(p):
                self.interaction = Interaction.GUIDE
            return
        if not eraser and self.tool == "laser":
            if self.laser_points:
                self.laser_points.clear()
                self.update()
            self.interaction = Interaction.LASER
            self._laser_add(p)
            return
        if not eraser and self.tool == "geometry":
            self.shape_start = self.shape_end = p
            self.interaction = Interaction.SHAPE
            self.update()
            return
        if not eraser and self.tool == "lasso":
            self.interaction = Interaction.SELECT
            self.selection.start(p)
            return
        if not eraser and self.tool in ("select", "text", "cover", "highlight"):
            if self.tool == "text":
                self.textRequested.emit(p)
                return
            if self.tool == "select":
                self.selected_item = None
                for item in reversed(self.page.items):
                    rect = QRectF(item.x, item.y, item.width, item.height)
                    if rect.adjusted(-5/self.zoom, -5/self.zoom, 5/self.zoom, 5/self.zoom).contains(p):
                        self.selected_item = item.id
                        resize = abs(p.x()-rect.right()) < 12/self.zoom and abs(p.y()-rect.bottom()) < 12/self.zoom
                        if not item.locked:
                            self.item_drag = (item, p, "resize" if resize else "move")
                            self.item_preview = item
                            self.interaction = Interaction.ITEM
                        break
                self.itemSelected.emit()
                self.update()
                return
            self.item_drag = (None, p, self.tool)
            self.interaction = Interaction.ITEM
            return
        if self.tool == "eraser" or eraser:
            self.interaction = Interaction.ERASE
            self.erase_before = list(self.page.strokes)
            self.erase_last = p
            self._erase_segment(p, p)
            self._invalidate(QRectF(p.x(), p.y(), 0, 0).adjusted(
                -self.eraser_radius-4/self.zoom, -self.eraser_radius-4/self.zoom,
                self.eraser_radius+4/self.zoom, self.eraser_radius+4/self.zoom))
        else:
            self.interaction = Interaction.DRAW
            self.live_chunks.clear()
            self.live_scale = 0
            self.guide_edge = self.ruler.snap_edge(p, self.zoom)
            if self.guide_edge is not None:
                p = self.ruler.project(p, self.guide_edge)
            self.builder = StrokeBuilder(self.brush, self.color, self.brush_width, self.smooth,
                                         self.zoom * self.devicePixelRatioF())
            self.builder.add(p.x(), p.y(), pressure, tx, ty)
            self._mark_preview()

    def _move(self, pos: QPointF, pressure=None, tx=0, ty=0):
        if self.pan_last is not None:
            self.pan += pos-self.pan_last
            self.pan_last = pos
            self.update()
            return
        p = self.to_world(pos)
        if self.interaction == Interaction.GUIDE:
            self.ruler.move(p)
            self.update()
            return
        if self.interaction == Interaction.LASER:
            self._laser_add(p)
            return
        if self.interaction == Interaction.SHAPE:
            self.shape_end = p
            self.update()
            return
        if self.interaction == Interaction.SELECT:
            self.selection.move(p)
            return
        if self.interaction == Interaction.ITEM and self.item_drag:
            item, start, mode = self.item_drag
            if mode == "move":
                self.item_preview = replace(item, x=item.x+p.x()-start.x(), y=item.y+p.y()-start.y())
            elif mode == "resize":
                self.item_preview = replace(item, width=max(8, item.width+p.x()-start.x()),
                                            height=max(8, item.height+p.y()-start.y()))
            else:
                self.item_preview = BoardItem("preview", mode, min(start.x(),p.x()), min(start.y(),p.y()),
                    abs(p.x()-start.x()), abs(p.y()-start.y()), color="#FFE34A" if mode == "highlight" else "#FFFFFF")
            self.update()
            return
        if not self.doc.infinite and self.erase_before is None and self.tool != "eraser" and not self.eraser_tip:
            p = QPointF(max(0, min(self.page.width, p.x())), max(0, min(self.page.height, p.y())))
        old = self.cursor_world
        self.cursor_world = p
        if self.erase_before is not None and self.erase_last is not None:
            self._erase_segment(self.erase_last, p)
            self.erase_last = p
            rad = self.eraser_radius + 4/self.zoom
            self._invalidate(QRectF(old, p).normalized().adjusted(-rad, -rad, rad, rad))
        elif self.builder:
            if self.guide_edge is not None:
                p = self.ruler.project(p, self.guide_edge)
            self.builder.add(p.x(), p.y(), pressure, tx, ty)
            self._mark_preview()
        elif self.tool == "eraser" or self.eraser_tip:
            rad = self.eraser_radius + 4/self.zoom
            self._invalidate(QRectF(old, p).normalized().adjusted(-rad, -rad, rad, rad))

    def _erase_segment(self, a: QPointF, b: QPointF):
        rad = self.eraser_radius + 4/self.zoom
        area = QRectF(a, b).normalized().adjusted(-rad, -rad, rad, rad)
        candidates = [(self.index.order[s.id], s) for s in self.index.query(area)]
        if not candidates:
            return
        if not self._zooming:
            self.index.set_path_scale(self.zoom*self.devicePixelRatioF())
        removed, added = erase_strokes(candidates, [(a.x(), a.y()), (b.x(), b.y())],
                                       self.eraser_radius, self.whole_erase,
                                       self.index.path, self.zoom*self.devicePixelRatioF())
        if removed:
            dirty = area
            if self.whole_erase:
                for _, stroke in removed:
                    dirty = dirty.united(self.index.bounds[stroke.id])
            self.edit_strokes(self.page_index, removed, added, dirty)

    def _finish_erase(self):
        if self.erase_before is None:
            return
        before, self.erase_before = self.erase_before, None
        self.erase_last = None
        old_ids = {s.id for s in before}
        current = self.page.strokes
        new_ids = {s.id for s in current}
        removed = [(i, s) for i, s in enumerate(before) if s.id not in new_ids]
        added = [(i, s) for i, s in enumerate(current) if s.id not in old_ids]
        if removed or added:
            self.undo_stack.push(AppliedStrokeEdit(self, self.page_index, removed, added, "Tẩy nét"))
            self.document_changed()

    def _end(self):
        if self.interaction == Interaction.GUIDE:
            self.ruler.drag = None
            self.interaction = Interaction.IDLE
        self.guide_edge = None
        if self.interaction == Interaction.LASER:
            self.interaction = Interaction.IDLE
        if self.interaction == Interaction.SHAPE:
            a, b = self.shape_start, self.shape_end
            self.shape_start = self.shape_end = None
            self.interaction = Interaction.IDLE
            if a is not None and b is not None and (b-a).manhattanLength()*self.zoom >= 3:
                shape = ink_shape(self.shape_kind, a, b, self.brush_width, self.color,
                                  self.shape_table, bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier))
                if shape:
                    self.undo_stack.push(StrokeEdit(self, self.page_index, [], [(len(self.page.strokes), shape)],
                                                    "Vẽ hình học"))
            self.update()
        if self.interaction == Interaction.SELECT:
            self.selection.finish()
            self.interaction = Interaction.IDLE
        if self.interaction == Interaction.ITEM:
            preview, drag = self.item_preview, self.item_drag
            self.item_preview = self.item_drag = None
            self.interaction = Interaction.IDLE
            if preview and drag and preview.width >= 2 and preview.height >= 2:
                old = drag[0]
                if old is None:
                    preview = replace(preview, id=uid())
                    items = [*self.page.items, preview]
                else:
                    items = [preview if i.id == old.id else i for i in self.page.items]
                self.selected_item = preview.id
                if preview != old:
                    self.undo_stack.push(ItemsEdit(self, self.page_index, items))
            self.update()
        if self.pan_last is not None:
            self.pan_last = None
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.space else Qt.CursorShape.CrossCursor)
        if self.builder:
            if self.builder.samples:
                s = self.builder.stroke()
                path = self._live_ink_path()
                self.undo_stack.push(StrokeEdit(self, self.page_index, [], [(len(self.page.strokes), s)], "Vẽ nét"))
                # Keep the exact live path on top until the next edit. It is
                # rasterized by the same painter before and after pen-up.
                self.index.paths[s.id] = path
                self.live_overlay_id = s.id
            self.builder = None
            self.live_chunks.clear()
            self.preview_count = -1
            self.update()
        self._finish_erase()
        self.interaction = Interaction.IDLE

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.fillRect(event.rect(), QColor("#f1dfe7"))
            world = self.to_world(QPointF(event.rect().topLeft()))
            visible = QRectF(world.x(), world.y(), event.rect().width()/self.zoom, event.rect().height()/self.zoom)
            painter.translate(self.pan)
            painter.scale(self.zoom, self.zoom)
            page_rect = QRectF(0, 0, self.page.width, self.page.height)
            area = visible if self.doc.infinite else page_rect.intersected(visible)
            if not self.doc.infinite:
                painter.fillRect(page_rect.translated(2/self.zoom, 3/self.zoom), QColor("#c8abb8"))
            if area.isEmpty():
                return
            painter.fillRect(area, QColor({"Bảng đen":"#202329", "Bảng xanh":"#175848"}.get(self.page.background, "#ffffff")))
            painter.save()
            painter.setClipRect(area)
            self._draw_grid(painter, area)
            if self.page.pdf_asset and self.page.pdf_asset in self.doc.assets:
                # Render fixed source regions only where the viewport intersects the page.
                side = 256
                scale = min(2, self.zoom*self.devicePixelRatioF()) if self._zooming else self.zoom*self.devicePixelRatioF()
                for ty in range(math.floor(area.top()/side), math.ceil(area.bottom()/side)):
                    for tx in range(math.floor(area.left()/side), math.ceil(area.right()/side)):
                        r = QRectF(tx*side, ty*side, side, side).intersected(page_rect)
                        if r.isEmpty():
                            continue
                        clip = pdf_region(self.page, r.x(), r.y(), r.width(), r.height())
                        image = self.pdf_cache.request(self.page.pdf_asset, self.doc.assets[self.page.pdf_asset],
                            self.page.pdf_page, clip, self.page.rotation, scale)
                        if image:
                            painter.drawImage(r, image)
            for item in self.page.items:
                if item.id in self.selection.hidden:
                    continue
                if self.item_preview and self.item_preview.id == item.id:
                    self._paint_item(painter, self.item_preview)
                else:
                    self._paint_item(painter, item)
            if self.item_preview and self.item_preview.id == "preview":
                self._paint_item(painter, self.item_preview)
            self._paint_ink(painter, area)
            if self.live_overlay_id and self.live_overlay_id in self.index.strokes:
                sid = self.live_overlay_id
                if self.index.bounds[sid].intersects(area):
                    stroke = self.index.strokes[sid]
                    paint_stroke(painter, stroke, self.index.path(stroke))
            if self.builder and self.builder.samples:
                if self.preview_count != len(self.builder.samples) or getattr(self, 'preview_area', None) != area:
                    from .document import Stroke
                    self.preview_stroke = Stroke("preview", self.builder.brush, self.builder.color,
                        self.builder.width, self.builder.smooth, (), self.builder.scale)
                    self.preview_path = self._live_ink_path(area)
                    self.preview_count = len(self.builder.samples)
                    self.preview_area = QRectF(area)
                paint_stroke(painter, self.preview_stroke, self.preview_path)
            if self.interaction == Interaction.SHAPE and self.shape_start is not None:
                line, text = shape_paths(self.shape_kind, self.shape_start, self.shape_end,
                    self.shape_table, bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier))
                painter.setPen(QPen(QColor(self.color), self.brush_width,
                                    Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.drawPath(line)
                painter.fillPath(text, QColor(self.color))
            if self.tool == "lasso":
                self.selection.paint(painter, area)
            self.ruler.paint(painter, self.zoom)
            if self.laser_points:
                painter.save()
                try:
                    painter.setPen(Qt.PenStyle.NoPen)
                    now = time.monotonic()
                    for point, stamp in self.laser_points:
                        alpha = max(0, round(220*(1-(now-stamp)/.8)))
                        painter.setBrush(QColor(225,29,72,alpha))
                        painter.drawEllipse(point, 5/self.zoom, 5/self.zoom)
                finally:
                    painter.restore()
            if (self.tool == "eraser" or self.eraser_tip or self.erase_before is not None) and self.cursor_inside:
                pen = QPen(QColor("#e11d48"))
                pen.setWidthF(1.5)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.setBrush(QColor(225, 29, 72, 28))
                painter.drawEllipse(self.cursor_world, self.eraser_radius, self.eraser_radius)
            if self.tool == "select":
                item = self.item_preview or next((i for i in self.page.items if i.id == self.selected_item), None)
                if item:
                    rect = QRectF(item.x, item.y, item.width, item.height)
                    pen = QPen(QColor("#E11D48"), 1, Qt.PenStyle.DashLine)
                    pen.setCosmetic(True)
                    painter.setPen(pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRect(rect)
                    painter.fillRect(QRectF(rect.right()-4/self.zoom, rect.bottom()-4/self.zoom,
                                             8/self.zoom, 8/self.zoom), QColor("#E11D48"))
            painter.restore()

        finally:
            painter.end()

    def _laser_add(self, p):
        now = time.monotonic()
        if self.laser_points:
            previous, _ = self.laser_points[-1]
            distance = (p-previous).manhattanLength()*self.zoom
            count = min(100, max(1, math.ceil(distance/5)))
            for i in range(1, count+1):
                self.laser_points.append((previous+(p-previous)*(i/count), now))
        else:
            self.laser_points.append((p, now))
        self.laser_timer.start()
        self._invalidate(QRectF(p, p).adjusted(-8/self.zoom,-8/self.zoom,8/self.zoom,8/self.zoom))

    def _fade_laser(self):
        now = time.monotonic()
        bounds = QRectF()
        for p, _ in self.laser_points:
            r = QRectF(p,p).adjusted(-8/self.zoom,-8/self.zoom,8/self.zoom,8/self.zoom)
            bounds = r if bounds.isEmpty() else bounds.united(r)
        while self.laser_points and now-self.laser_points[0][1] > .8:
            self.laser_points.popleft()
        if not bounds.isEmpty():
            self._invalidate(bounds)
        if not self.laser_points:
            self.laser_timer.stop()

    def _paint_item(self, painter, item):
        rect = QRectF(item.x, item.y, item.width, item.height)
        if not rect.intersects(QRectF(0, 0, self.page.width, self.page.height)) and not self.doc.infinite:
            return
        painter.save()
        try:
            if item.kind == "image":
                key = (item.asset, item.crop, item.rotation)
                if key not in self.item_images:
                    if len(self.item_images) > 64:
                        self.item_images.clear()
                    self.item_images[key] = image_for_item(item, self.doc.assets)
                painter.drawImage(rect, self.item_images[key])
            elif item.kind == "cover":
                painter.fillRect(rect, QColor("white"))
            elif item.kind == "highlight":
                color = QColor(item.color)
                color.setAlpha(77)
                painter.fillRect(rect, color)
            elif item.kind == "text":
                font = QFont("Nunito")
                painter.setPen(QColor(item.color))
                if item.rotation:
                    painter.translate(rect.center())
                    painter.rotate(item.rotation)
                    w, h = item_size(item)
                    rect = QRectF(-w/2, -h/2, w, h)
                size = item.font_size
                flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
                while size >= 4:
                    font.setPixelSize(max(4, round(size)))
                    if rect.contains(QFontMetricsF(font).boundingRect(rect, int(flags), item.text)):
                        break
                    size *= .9
                painter.setFont(font)
                painter.drawText(rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop |
                                 Qt.TextFlag.TextWordWrap, item.text)
        finally:
            painter.restore()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.filesDropped.emit([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
        event.acceptProposedAction()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.WindowDeactivate and watched is self.window():
            self.cancel_input()
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if event.key() == Qt.Key.Key_Escape and event.type() == QEvent.Type.KeyPress and self.interaction != Interaction.IDLE:
                self.cancel_input()
                return True
            if event.key() == Qt.Key.Key_Space and self.window().isActiveWindow():
                from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QTextEdit
                if isinstance(QApplication.focusWidget(), (QLineEdit, QTextEdit, QAbstractSpinBox, QComboBox)):
                    return False
                if not event.isAutoRepeat():
                    self.space = event.type() == QEvent.Type.KeyPress
                    self.setCursor(Qt.CursorShape.OpenHandCursor if self.space else Qt.CursorShape.CrossCursor)
                return True
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event):
        if event.source() != Qt.MouseEventSource.MouseEventNotSynthesized:
            event.accept()
            return
        if self.tablet_active:
            self.cancel_input()
        self.setFocus()
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_last = event.position()
            self.interaction = Interaction.PAN
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif event.button() == Qt.MouseButton.LeftButton:
            self._start(event.position())
        event.accept()

    def mouseMoveEvent(self, event):
        if event.source() != Qt.MouseEventSource.MouseEventNotSynthesized:
            event.accept()
            return
        if self.tablet_active:
            self.cancel_input()
        self.cursor_inside = True
        self._move(event.position())
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.source() == Qt.MouseEventSource.MouseEventNotSynthesized:
            self._end()
        event.accept()

    def enterEvent(self, event):
        self.cursor_inside = True
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.cursor_inside = False
        self.update()
        super().leaveEvent(event)

    def focusOutEvent(self, event):
        self.cancel_input()
        super().focusOutEvent(event)

    def tabletEvent(self, event):
        self._last_tablet = time.monotonic()
        pressure, tx, ty = event.pressure(), event.xTilt(), event.yTilt()
        eraser = event.pointingDevice().pointerType().name == "Eraser"
        self.eraser_tip = eraser
        if event.type() == QEvent.Type.TabletPress:
            self.tablet_active = True
            self.setFocus()
            self._start(event.position(), pressure, tx, ty, eraser)
        elif event.type() == QEvent.Type.TabletMove:
            self.cursor_inside = True
            self._move(event.position(), pressure, tx, ty)
        elif event.type() == QEvent.Type.TabletRelease:
            self._end()
            self.tablet_active = False
        event.accept()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if not delta:
            delta = event.pixelDelta().y()
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.pan += QPointF(delta, 0)
            self.update()
        elif delta:
            self.zoom_at(self.zoom * (1.18 ** (delta / 120)), event.position())
        event.accept()

    def event(self, event):
        kind = event.type()
        if kind in (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate,
                    QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            # Ignore touch while the pen is in use and briefly after it leaves.
            if self.tablet_active or time.monotonic() - getattr(self, "_last_tablet", -100) < .5:
                event.accept()
                return True
            if kind == QEvent.Type.TouchCancel:
                self.cancel_input()
                self.touch_gesture, self.touch_pair = False, None
            elif kind == QEvent.Type.TouchEnd:
                if not self.touch_gesture:
                    self._end()
                self.touch_gesture, self.touch_pair = False, None
            else:
                points = [p.position() for p in event.points() if p.state().name != "Released"]
                if len(points) >= 2:
                    if not self.touch_gesture:
                        self.cancel_input()
                    self.touch_gesture = True
                    center = (points[0] + points[1]) / 2
                    distance = max(1.0, math.hypot(points[0].x()-points[1].x(), points[0].y()-points[1].y()))
                    if self.touch_pair:
                        old_center, old_distance = self.touch_pair
                        self.zoom_at(self.zoom * distance / old_distance, old_center)
                        self.pan += center - old_center
                        self.update()
                    self.touch_pair = (center, distance)
                elif len(points) == 1 and not self.touch_gesture:
                    if kind == QEvent.Type.TouchBegin:
                        self._start(points[0])
                    else:
                        self._move(points[0])
            event.accept()
            return True
        return super().event(event)
        painter.end()

    def _draw_grid(self, painter: QPainter, area: QRectF):
        bg = self.page.background
        if bg not in ("Kẻ ngang", "Ô ly", "Chấm"):
            return
        step = 24.0
        while step*self.zoom < 12:
            step *= 2
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        from PySide6.QtGui import QPen
        pen = QPen(QColor("#d9e5ec"))
        pen.setWidthF(0)
        painter.setPen(pen)
        x0, y0 = math.floor(area.left()/step)*step, math.floor(area.top()/step)*step
        if bg == "Chấm":
            pen.setColor(QColor("#aabfcf"))
            painter.setPen(pen)
            x = x0
            while x <= area.right():
                y = y0
                while y <= area.bottom():
                    painter.drawPoint(QPointF(x, y))
                    y += step
                x += step
        else:
            y = y0
            while y <= area.bottom():
                painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
                y += step
            if bg == "Ô ly":
                x = x0
                while x <= area.right():
                    painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
                    x += step
        painter.restore()
