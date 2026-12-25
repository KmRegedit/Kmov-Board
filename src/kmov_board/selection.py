"""Lasso selection, affine editing and clipboard support for board ink and objects."""
from dataclasses import asdict, replace
import base64
import json
import math

from PySide6.QtCore import QByteArray, QMimeData, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen, QTransform, QUndoCommand
from PySide6.QtWidgets import QApplication

from .document import BoardItem, Sample, Stroke, uid
from .geometry import around, transformed_item, transformed_stroke
from .brush import paint_stroke

MIME = "application/x-kmov-board-selection"


class SelectionEdit(QUndoCommand):
    def __init__(self, selection, removed, added, before_items, after_items,
                 before_ids, after_ids, label):
        super().__init__(label)
        self.selection, self.canvas = selection, selection.canvas
        self.page = self.canvas.page_index
        self.removed, self.added = removed, added
        self.before_items, self.after_items = before_items, after_items
        self.before_ids, self.after_ids = before_ids, after_ids

    def apply(self, removed, added, items, ids):
        c = self.canvas
        if removed or added:
            c.edit_strokes(self.page, removed, added)
        c.doc.pages[self.page].items = list(items)
        if c.page_index == self.page:
            self.selection.set_ids(*ids)
            c.update()
        c.document_changed()

    def redo(self):
        self.apply(self.removed, self.added, self.after_items, self.after_ids)

    def undo(self):
        self.apply(self.added, self.removed, self.before_items, self.before_ids)


class Selection:
    def __init__(self, canvas):
        self.canvas = canvas
        self.strokes, self.items = set(), set()
        self.trail = []
        self.mode = None
        self.start_point = QPointF()
        self.transform = QTransform()
        self.angle, self.sx, self.sy = 0, 1, 1
        self.hidden = set()
        self.clip_count = 0

    def ids(self):
        return set(self.strokes), set(self.items)

    def set_ids(self, strokes=(), items=()):
        self.strokes, self.items = set(strokes), set(items)
        self.canvas.selected_item = next(iter(self.items)) if len(self.items) == 1 else None
        self.canvas.itemSelected.emit()
        self.canvas.update()

    def clear(self):
        self.cancel()
        self.set_ids()

    def members(self):
        c = self.canvas
        strokes = [(c.index.order[sid], c.index.strokes[sid]) for sid in self.strokes
                   if sid in c.index.strokes]
        strokes.sort(key=lambda pair: pair[0])
        items = [i for i in c.page.items if i.id in self.items] if self.items else []
        return strokes, items

    def bounds(self):
        c = self.canvas
        strokes, items = self.members()
        r = QRectF()
        for _, stroke in strokes:
            b = c.index.path(stroke).boundingRect()
            r = b if r.isEmpty() else r.united(b)
        for item in items:
            b = QRectF(item.x,item.y,item.width,item.height)
            r = b if r.isEmpty() else r.united(b)
        return r

    def handles(self, r):
        return r.bottomRight(), QPointF(r.center().x(), r.top()-24/self.canvas.zoom)

    def start(self, p):
        r = self.bounds()
        self.start_point = p
        self.transform = QTransform()
        self.angle, self.sx, self.sy = 0, 1, 1
        resize, rotate = self.handles(r)
        tolerance = 12/self.canvas.zoom
        near = lambda q: (q-p).manhattanLength() <= tolerance
        if not r.isEmpty() and near(rotate):
            self.mode = "rotate"
        elif not r.isEmpty() and near(resize):
            self.mode = "resize"
        elif not r.isEmpty() and r.adjusted(-3/self.canvas.zoom,-3/self.canvas.zoom,
                                             3/self.canvas.zoom,3/self.canvas.zoom).contains(p):
            self.mode = "move"
        else:
            self.mode, self.trail = "lasso", [p]
        if self.mode != "lasso":
            self.original_bounds = r
            self.hidden = set(self.strokes) | set(self.items)
            self.canvas.invalidate_tiles(r.adjusted(-4,-4,4,4))
        self.canvas.update()

    def move(self, p):
        if self.mode == "lasso":
            if not self.trail or (p-self.trail[-1]).manhattanLength() > 1/self.canvas.zoom:
                self.trail.append(p)
        elif self.mode:
            r, a = self.original_bounds, self.start_point
            if self.mode == "move":
                self.transform = QTransform.fromTranslate(p.x()-a.x(), p.y()-a.y())
            elif self.mode == "resize":
                self.sx = max(.03, (p.x()-r.left())/max(1,r.width()))
                self.sy = max(.03, (p.y()-r.top())/max(1,r.height()))
                if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
                    self.sx = self.sy = max(self.sx, self.sy)
                t = QTransform()
                t.translate(r.left(),r.top()); t.scale(self.sx,self.sy); t.translate(-r.left(),-r.top())
                self.transform = t
            else:
                center = r.center()
                delta = math.atan2(p.y()-center.y(),p.x()-center.x()) - math.atan2(a.y()-center.y(),a.x()-center.x())
                self.angle = math.degrees(delta)
                if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
                    self.angle = round(self.angle/15)*15
                self.transform = around(center, self.angle)
        self.canvas.update()

    def finish(self):
        c = self.canvas
        mode, self.mode = self.mode, None
        if mode == "lasso":
            path = QPainterPath()
            if len(self.trail) < 3:
                path.addEllipse(self.start_point, 6/c.zoom, 6/c.zoom)
            else:
                path.moveTo(self.trail[0])
                for p in self.trail[1:]: path.lineTo(p)
                path.closeSubpath()
            bounds = path.boundingRect()
            if bounds.width() < 2/c.zoom or bounds.height() < 2/c.zoom:
                path = QPainterPath()
                path.addEllipse(self.start_point, 6/c.zoom, 6/c.zoom)
                bounds = path.boundingRect()
            strokes = {s.id for s in c.index.query(bounds)
                       if c.index.path(s).intersects(path) or path.contains(c.index.path(s).boundingRect())}
            items = {i.id for i in c.page.items if not i.locked and
                     path.intersects(QRectF(i.x,i.y,i.width,i.height))}
            if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier:
                strokes |= self.strokes; items |= self.items
            self.trail = []
            self.set_ids(strokes, items)
            return
        self.hidden.clear()
        if mode and not self.transform.isIdentity():
            self.apply_transform(self.transform, self.angle, self.sx, self.sy)
        else:
            c.invalidate_tiles(self.bounds().adjusted(-4,-4,4,4))
            c.update()
        self.transform = QTransform()

    def cancel(self):
        if self.mode:
            self.mode = None
            self.hidden.clear()
            self.trail = []
            self.transform = QTransform()
            self.canvas.invalidate_tiles(self.bounds().adjusted(-4,-4,4,4))
            self.canvas.update()

    def apply_transform(self, t, angle=0, sx=1, sy=1):
        c = self.canvas
        strokes, items = self.members()
        scale = math.sqrt(abs(sx*sy))
        added = [(i,transformed_stroke(s,t,scale)) for i,s in strokes]
        after = [transformed_item(i,t,angle,sx,sy) if i.id in self.items else i for i in c.page.items]
        c.undo_stack.push(SelectionEdit(self, strokes, added, c.page.items, after,
                                        self.ids(), self.ids(), "Biến đổi vùng chọn"))

    def rotate(self, angle):
        r = self.bounds()
        if not r.isEmpty():
            self.apply_transform(around(r.center(), angle), angle)

    def resize(self, width, height):
        r = self.bounds()
        if r.isEmpty(): return
        sx, sy = width/max(1,r.width()), height/max(1,r.height())
        t = QTransform()
        t.translate(r.left(),r.top()); t.scale(sx,sy); t.translate(-r.left(),-r.top())
        self.apply_transform(t, 0, sx, sy)

    def recolor(self, color):
        c = self.canvas
        strokes, _ = self.members()
        added = [(i,replace(s,color=color)) for i,s in strokes]
        after = [replace(i,color=color) if i.id in self.items and i.kind in ("text","highlight")
                 else i for i in c.page.items]
        if strokes or self.items:
            c.undo_stack.push(SelectionEdit(self, strokes, added, c.page.items, after,
                                            self.ids(), self.ids(), "Đổi màu vùng chọn"))

    def delete(self):
        c = self.canvas
        strokes, _ = self.members()
        if strokes or self.items:
            after = [i for i in c.page.items if i.id not in self.items]
            c.undo_stack.push(SelectionEdit(self, strokes, [], c.page.items, after,
                                            self.ids(), (set(),set()), "Xóa vùng chọn"))

    def paint(self, painter, area):
        if self.mode == "lasso" and self.trail:
            path = QPainterPath(self.trail[0])
            for p in self.trail[1:]: path.lineTo(p)
            path.closeSubpath()
            pen = QPen(QColor("#E11D48"), 1, Qt.PenStyle.DashLine); pen.setCosmetic(True)
            painter.setPen(pen); painter.setBrush(QColor(225,29,72,25)); painter.drawPath(path)
            return
        r = self.bounds()
        if r.isEmpty(): return
        if self.hidden:
            painter.save()
            painter.setTransform(self.transform, True)
            strokes, items = self.members()
            for _,s in strokes:
                paint_stroke(painter,s,self.canvas.index.path(s))
            for i in items: self.canvas._paint_item(painter,i)
            painter.restore()
            r = self.transform.mapRect(r)
        pen = QPen(QColor("#E11D48"), 1, Qt.PenStyle.DashLine); pen.setCosmetic(True)
        painter.setPen(pen); painter.setBrush(Qt.BrushStyle.NoBrush); painter.drawRect(r)
        resize, rotate = self.handles(r)
        painter.drawLine(QPointF(r.center().x(),r.top()), rotate)
        painter.setBrush(QColor("white"))
        d = 4/self.canvas.zoom
        painter.drawRect(QRectF(resize.x()-d,resize.y()-d,2*d,2*d))
        painter.drawEllipse(rotate,d,d)

    def copy(self):
        strokes, items = self.members()
        if not strokes and not items: return False
        assets = {i.asset: base64.b64encode(self.canvas.doc.assets[i.asset]).decode("ascii")
                  for i in items if i.asset in self.canvas.doc.assets}
        data = dict(strokes=[asdict(s) for _,s in strokes], items=[asdict(i) for i in items], assets=assets)
        mime = QMimeData()
        mime.setData(MIME, QByteArray(json.dumps(data,ensure_ascii=False).encode("utf-8")))
        QApplication.clipboard().setMimeData(mime)
        self.clip_count = 0
        return True

    def paste(self):
        mime = QApplication.clipboard().mimeData()
        if not mime or not mime.hasFormat(MIME): return False
        data = json.loads(bytes(mime.data(MIME)).decode("utf-8"))
        c = self.canvas
        for key, value in data.get("assets", {}).items():
            c.doc.assets[key] = base64.b64decode(value)
        self.clip_count += 1
        delta = 18*self.clip_count
        t = QTransform.fromTranslate(delta,delta)
        added = []
        for raw in data["strokes"]:
            raw["samples"] = tuple(Sample(**p) for p in raw["samples"])
            raw["contours"] = tuple(tuple(tuple(p) for p in ring) for ring in raw.get("contours", ()))
            s = transformed_stroke(Stroke(**raw), t)
            added.append((len(c.page.strokes)+len(added),replace(s,id=uid())))
        items = []
        for raw in data["items"]:
            if raw.get("crop"): raw["crop"] = tuple(raw["crop"])
            i = BoardItem(**raw)
            items.append(replace(i,id=uid(),x=i.x+delta,y=i.y+delta,locked=False))
        ids = ({s.id for _,s in added},{i.id for i in items})
        c.undo_stack.push(SelectionEdit(self, [], added, c.page.items, [*c.page.items,*items],
                                        self.ids(), ids, "Dán vùng chọn"))
        c.tool = "lasso"
        return True
