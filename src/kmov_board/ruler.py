"""A movable, rotatable on-screen ruler for straight pen strokes."""
import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QTransform


class RulerGuide:
    def __init__(self):
        self.visible = False
        self.center = QPointF()
        self.angle = 0
        self.length = 320
        self.drag = None

    def transform(self):
        t = QTransform()
        t.translate(self.center.x(), self.center.y())
        t.rotate(self.angle)
        return t

    def local(self, p):
        inverse, _ = self.transform().inverted()
        return inverse.map(p)

    def start(self, p):
        q = self.local(p)
        if abs(q.x()) > self.length/2+15 or abs(q.y()) > 22:
            return False
        rotate = abs(q.x()) > self.length/2-18
        self.drag = (p, QPointF(self.center), self.angle, rotate)
        return True

    def move(self, p):
        if not self.drag: return
        start, center, angle, rotate = self.drag
        if rotate:
            a = math.atan2(start.y()-center.y(), start.x()-center.x())
            b = math.atan2(p.y()-center.y(), p.x()-center.x())
            self.angle = angle+math.degrees(b-a)
        else:
            self.center = center+p-start

    def snap_edge(self, p, zoom):
        if not self.visible: return None
        q = self.local(p)
        if abs(q.x()) > self.length/2: return None
        edge = -14 if q.y() < 0 else 14
        return edge if abs(q.y()-edge) < 10/zoom else None

    def project(self, p, edge):
        q = self.local(p)
        return self.transform().map(QPointF(max(-self.length/2,min(self.length/2,q.x())), edge))

    def paint(self, painter, zoom):
        if not self.visible: return
        painter.save()
        try:
            painter.setTransform(self.transform(), True)
            painter.setPen(QPen(QColor("#A20C39"), 1/zoom))
            painter.setBrush(QColor(255, 213, 225, 175))
            painter.drawRoundedRect(QRectF(-self.length/2,-14,self.length,28), 4, 4)
            for i in range(int(self.length/5)+1):
                x = -self.length/2+i*5
                d = 9 if i%5 == 0 else 4
                painter.drawLine(QPointF(x,-14),QPointF(x,-14+d))
                painter.drawLine(QPointF(x,14),QPointF(x,14-d))
            painter.setPen(QPen(QColor("#E11D48"), 1/zoom))
            for x in (-self.length/2+7,self.length/2-7):
                painter.drawEllipse(QPointF(x,0),4,4)
        finally:
            painter.restore()
