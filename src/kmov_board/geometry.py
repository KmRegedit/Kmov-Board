"""Editable geometric ink and selection transforms in board coordinates."""
from dataclasses import replace
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPainterPath, QPainterPathStroker, QTransform

from .document import Sample, Stroke, uid

SHAPES = {
    "line": "Đường thẳng", "arrow": "Mũi tên", "rect": "Hình chữ nhật",
    "ellipse": "Elip", "triangle": "Tam giác", "cube": "Hình lập phương",
    "cylinder": "Hình trụ", "cone": "Hình nón", "sphere": "Hình cầu",
    "pyramid": "Hình chóp",
    "axes": "Hệ trục tọa độ", "ruler": "Thước chia vạch", "compass": "Compa",
    "variation": "Bảng biến thiên",
}


def polyline(path, points, close=False):
    if not points:
        return
    path.moveTo(*points[0])
    for p in points[1:]:
        path.lineTo(*p)
    if close:
        path.closeSubpath()


def shape_paths(kind, a, b, table=None, constrain=False):
    """Return a centerline path and a filled text path."""
    x, y = a.x(), a.y()
    u, v = b.x(), b.y()
    if constrain:
        if kind in ("line", "arrow", "ruler"):
            angle = round(math.atan2(v-y, u-x)/(math.pi/4))*(math.pi/4)
            length = math.hypot(u-x, v-y)
            u, v = x+length*math.cos(angle), y+length*math.sin(angle)
        elif kind in ("rect", "ellipse", "cube"):
            side = max(abs(u-x), abs(v-y))
            u, v = x+math.copysign(side, u-x), y+math.copysign(side, v-y)
    line, text = QPainterPath(), QPainterPath()
    r = QRectF(QPointF(x,y), QPointF(u,v)).normalized()
    if kind in ("line", "arrow", "ruler"):
        polyline(line, [(x,y),(u,v)])
        angle = math.atan2(v-y, u-x)
        length = math.hypot(u-x,v-y)
        if kind == "arrow":
            head = min(18, length*.3)
            polyline(line, [(u-head*math.cos(angle-.48),v-head*math.sin(angle-.48)),
                            (u,v),(u-head*math.cos(angle+.48),v-head*math.sin(angle+.48))])
        if kind == "ruler" and length > 1:
            step = max(5, length/100)
            for i in range(int(length/step)+1):
                d, tick = i*step, 10 if i%5 == 0 else 5
                px, py = x+d*math.cos(angle), y+d*math.sin(angle)
                polyline(line, [(px,py),(px-tick*math.sin(angle),py+tick*math.cos(angle))])
    elif kind == "rect":
        line.addRect(r)
    elif kind == "ellipse":
        line.addEllipse(r)
    elif kind == "triangle":
        polyline(line, [(r.center().x(),r.top()),(r.right(),r.bottom()),(r.left(),r.bottom())], True)
    elif kind == "cube":
        d = min(r.width(),r.height())*.25
        front = r.adjusted(0,d,-d,0)
        line.addRect(front)
        back = front.translated(d,-d)
        line.addRect(back)
        for p,q in zip((front.topLeft(),front.topRight(),front.bottomLeft(),front.bottomRight()),
                       (back.topLeft(),back.topRight(),back.bottomLeft(),back.bottomRight())):
            line.moveTo(p); line.lineTo(q)
    elif kind in ("cylinder", "cone", "sphere", "pyramid"):
        cx, cy = r.center().x(), r.center().y()
        if kind == "sphere":
            line.addEllipse(r)
            line.addEllipse(QRectF(cx-r.width()*.22, r.top(), r.width()*.44, r.height()))
            line.addEllipse(QRectF(r.left(), cy-r.height()*.18, r.width(), r.height()*.36))
        elif kind in ("cylinder", "cone"):
            eh = r.height()*.22
            bottom = QRectF(r.left(), r.bottom()-eh, r.width(), eh)
            line.addEllipse(bottom)
            if kind == "cylinder":
                top = QRectF(r.left(),r.top(),r.width(),eh)
                line.addEllipse(top)
                polyline(line, [(r.left(),top.center().y()),(r.left(),bottom.center().y())])
                polyline(line, [(r.right(),top.center().y()),(r.right(),bottom.center().y())])
            else:
                polyline(line, [(r.left(),bottom.center().y()),(cx,r.top()),
                                (r.right(),bottom.center().y())])
        else:
            base = [(r.left(),r.bottom()-r.height()*.16),
                    (cx,r.bottom()-r.height()*.33),(r.right(),r.bottom()-r.height()*.16),
                    (cx,r.bottom())]
            polyline(line, base, True)
            for p in base:
                polyline(line, [(cx,r.top()),p])
    elif kind == "compass":
        radius = math.hypot(u-x,v-y)
        line.addEllipse(QPointF(x,y), radius, radius)
        cross = min(5, radius/4)
        polyline(line, [(x-cross,y),(x+cross,y)])
        polyline(line, [(x,y-cross),(x,y+cross)])
    elif kind == "axes":
        cx, cy = r.center().x(), r.center().y()
        polyline(line, [(r.left(),cy),(r.right(),cy)])
        polyline(line, [(cx,r.bottom()),(cx,r.top())])
        d = min(10, r.width()/10, r.height()/10)
        polyline(line, [(r.right()-d,cy-d/2),(r.right(),cy),(r.right()-d,cy+d/2)])
        polyline(line, [(cx-d/2,r.top()+d),(cx,r.top()),(cx+d/2,r.top()+d)])
        step = max(10, min(r.width(),r.height())/10)
        for i in range(1, min(100, int(r.width()/step)+1)):
            px = r.left()+i*step
            polyline(line, [(px,cy-3),(px,cy+3)])
        for i in range(1, min(100, int(r.height()/step)+1)):
            py = r.top()+i*step
            polyline(line, [(cx-3,py),(cx+3,py)])
        add_label(text, "x", r.right()-10, cy+16, max(8,min(16,d*1.5)))
        add_label(text, "y", cx+7, r.top()+12, max(8,min(16,d*1.5)))
        add_label(text, "O", cx+5, cy+13, 10)
    elif kind == "variation":
        rows = table or [["x", "-∞", "a", "+∞"], ["f'(x)", "+", "0", "-"],
                         ["f(x)", "↗", "Cực trị", "↘"]]
        nr, nc = len(rows), max(map(len, rows))
        if nr and nc and r.width() > 1 and r.height() > 1:
            cw, ch = r.width()/nc, r.height()/nr
            line.addRect(r)
            for i in range(1,nr):
                polyline(line, [(r.left(),r.top()+i*ch),(r.right(),r.top()+i*ch)])
            for j in range(1,nc):
                polyline(line, [(r.left()+j*cw,r.top()),(r.left()+j*cw,r.bottom())])
            size = max(5, min(18, ch*.38, cw*.22))
            for i, row in enumerate(rows):
                for j, value in enumerate(row):
                    font = QFont("Nunito"); font.setPixelSize(round(size))
                    glyph = QPainterPath()
                    glyph.addText(QPointF(0,0), font, str(value))
                    box = glyph.boundingRect()
                    glyph.translate(r.left()+(j+.5)*cw-box.center().x(),
                                    r.top()+(i+.5)*ch-box.center().y())
                    text.addPath(glyph)
    return line, text


def add_label(path, label, x, y, size):
    font = QFont("Nunito")
    font.setPixelSize(round(size))
    path.addText(QPointF(x,y), font, label)


def ink_shape(kind, a, b, width, color, table=None, constrain=False):
    line, text = shape_paths(kind, a, b, table, constrain)
    pen = QPainterPathStroker()
    pen.setWidth(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    # Flatten at high resolution to retain smooth curves at board zoom.
    scale = QTransform.fromScale(12,12)
    filled = scale.map(pen.createStroke(line).united(text)).simplified()
    contours = tuple(tuple((p.x()/12,p.y()/12) for p in poly)
                     for poly in filled.toSubpathPolygons() if len(poly) >= 3)
    if not contours:
        return None
    return Stroke(uid(), "Bút bi", color, width, 0,
                  (Sample(a.x(),a.y(),0), Sample(b.x(),b.y(),1)), 1, contours, kind)


def transformed_stroke(stroke, transform, width_scale=1):
    def point(x,y):
        p = transform.map(QPointF(x,y))
        return p.x(), p.y()
    samples = tuple(replace(s, x=point(s.x,s.y)[0], y=point(s.x,s.y)[1]) for s in stroke.samples)
    contours = tuple(tuple(point(x,y) for x,y in c) for c in stroke.contours)
    return replace(stroke, samples=samples, contours=contours,
                   width=max(.1, min(200, stroke.width*width_scale)))


def around(center, angle=0, sx=1, sy=1):
    t = QTransform()
    t.translate(center.x(), center.y())
    t.rotate(angle)
    t.scale(sx, sy)
    t.translate(-center.x(), -center.y())
    return t


def item_size(item):
    if item.base_width and item.base_height:
        return item.base_width, item.base_height
    return (item.height,item.width) if item.rotation % 180 == 90 else (item.width,item.height)


def transformed_item(item, transform, angle=0, sx=1, sy=1):
    old = QRectF(item.x,item.y,item.width,item.height)
    center = transform.map(old.center())
    bw, bh = item_size(item)
    bw, bh = max(2,bw*abs(sx)), max(2,bh*abs(sy))
    rotation = (item.rotation+angle)%360
    rad = math.radians(rotation)
    w = abs(bw*math.cos(rad))+abs(bh*math.sin(rad))
    h = abs(bw*math.sin(rad))+abs(bh*math.cos(rad))
    return replace(item, x=center.x()-w/2, y=center.y()-h/2, width=w, height=h,
                   rotation=rotation, base_width=bw, base_height=bh)
