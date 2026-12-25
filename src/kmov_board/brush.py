"""Screen-aware filtering, centripetal curves and round ink outlines."""
from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
import math
import time

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPainterPathStroker, QPolygonF

from .document import Sample, Stroke, uid

PRESETS = {"Bút bi": 2.6, "Bút máy": 4.0, "Bút chì": 2.8, "Bút lông": 8.0, "Dạ quang": 18.0}


def distance(a: Sample, b: Sample) -> float:
    return math.hypot(b.x-a.x, b.y-a.y)


def mix(a: Sample, b: Sample, t: float) -> Sample:
    return Sample(*(x + (y-x)*t for x, y in zip(
        (a.x, a.y, a.t, a.pressure, a.tilt_x, a.tilt_y),
        (b.x, b.y, b.t, b.pressure, b.tilt_x, b.tilt_y))))


class OneEuro:
    """Adaptive low-pass filter. Coordinates and speed are in screen pixels."""
    def __init__(self, smoothing: float):
        self.smoothing = max(0.0, min(100.0, smoothing)) / 100
        self.reset()

    def reset(self):
        self.raw = self.filtered = None
        self.velocity = (0.0, 0.0)

    @staticmethod
    def alpha(cutoff: float, dt: float) -> float:
        return 1 / (1 + 1 / (2 * math.pi * cutoff * dt))

    def filter(self, x: float, y: float, t: float) -> tuple[float, float, float]:
        if self.raw is None:
            self.raw = self.filtered = (x, y, t)
            return x, y, 0.0
        rx, ry, rt = self.raw
        fx, fy, _ = self.filtered
        dt = max(.001, min(.1, t-rt))
        da = self.alpha(1.0, dt)
        vx = self.velocity[0] + da*((x-rx)/dt-self.velocity[0])
        vy = self.velocity[1] + da*((y-ry)/dt-self.velocity[1])
        speed = math.hypot(vx, vy)
        cutoff = 2 + 18*(1-self.smoothing) + .035*speed
        a = 1.0 if self.smoothing == 0 else self.alpha(cutoff, dt)
        nx, ny = fx+a*(x-fx), fy+a*(y-fy)
        self.raw, self.filtered, self.velocity = (x, y, t), (nx, ny, t), (vx, vy)
        return nx, ny, speed


def sharp_turn(a, b, c, threshold=.30) -> bool:
    ux, uy, vx, vy = b[0]-a[0], b[1]-a[1], c[0]-b[0], c[1]-b[1]
    den = math.hypot(ux, uy) * math.hypot(vx, vy)
    return den > 1e-9 and (ux*vx+uy*vy)/den < threshold


class StrokeBuilder:
    def __init__(self, brush: str, color: str, width: float, smooth: float, capture_scale: float = 1):
        self.brush, self.color, self.width, self.smooth = brush, color, width, smooth
        self.scale = max(.05, min(64.0, capture_scale))
        self.filter = OneEuro(smooth)
        self.started = time.monotonic()
        self.samples: list[Sample] = []
        self.raw_points: list[tuple[float, float, float]] = []
        self.mouse_pressure = .5

    def add(self, x: float, y: float, pressure: float | None = None,
            tilt_x: float = 0, tilt_y: float = 0, t: float | None = None):
        t = time.monotonic()-self.started if t is None else t
        sx, sy = x*self.scale, y*self.scale
        if self.raw_points and math.hypot(sx-self.raw_points[-1][0], sy-self.raw_points[-1][1]) < .3:
            return
        if len(self.raw_points) >= 2:
            a, b = self.raw_points[-2], self.raw_points[-1]
            # Preserve deliberate corners instead of rounding off a zigzag.
            if min(math.hypot(b[0]-a[0], b[1]-a[1]), math.hypot(sx-b[0], sy-b[1])) >= 2 and sharp_turn(a, b, (sx, sy)):
                if self.samples:
                    self.samples[-1] = replace(self.samples[-1], x=b[0]/self.scale, y=b[1]/self.scale)
                self.filter.reset()
                self.filter.filter(b[0], b[1], b[2])
        nx, ny, speed = self.filter.filter(sx, sy, t)
        if pressure is None:
            # A mouse has no pressure sensor. Keep the simulation deliberately subtle.
            target = .5 + .04*(1-2*min(1.0, speed/1200))
            self.mouse_pressure += .2*(target-self.mouse_pressure)
            pressure = self.mouse_pressure
        sample = Sample(nx/self.scale, ny/self.scale, t, max(0, min(1, pressure)), tilt_x, tilt_y)
        if len(self.samples) > 12:
            first = self.samples[0]
            if math.hypot(sx-first.x*self.scale, sy-first.y*self.scale) < 1.2:
                sample = replace(sample, x=first.x, y=first.y)
        self.samples.append(sample)
        self.raw_points.append((sx, sy, t))
        if len(self.raw_points) > 2:
            del self.raw_points[:-2]

    def preview(self) -> Stroke:
        return Stroke("preview", self.brush, self.color, self.width, self.smooth,
                      tuple(self.samples), self.scale)

    def stroke(self) -> Stroke:
        return replace(self.preview(), id=uid())


def _tangent(a: Sample, b: Sample, c: Sample, d: Sample) -> tuple[float, float, float, float]:
    # Non-uniform Catmull-Rom, alpha = 1/2 (centripetal).
    t0 = 0.0
    t1 = t0 + math.sqrt(max(distance(a, b), 1e-9))
    t2 = t1 + math.sqrt(max(distance(b, c), 1e-9))
    t3 = t2 + math.sqrt(max(distance(c, d), 1e-9))
    dt = t2-t1
    def first(av, bv, cv):
        return dt*((bv-av)/(t1-t0) - (cv-av)/(t2-t0) + (cv-bv)/(t2-t1))
    def last(bv, cv, dv):
        return dt*((cv-bv)/(t2-t1) - (dv-bv)/(t3-t1) + (dv-cv)/(t3-t2))
    return first(a.x,b.x,c.x), first(a.y,b.y,c.y), last(b.x,c.x,d.x), last(b.y,c.y,d.y)


def interpolate(samples: tuple[Sample, ...], scale: float = 1.0) -> list[Sample]:
    """Flatten the spline and resample by arc length, about one physical pixel apart."""
    scale = max(.05, min(64.0, scale))
    clean: list[Sample] = []
    for p in samples:
        if not clean or distance(clean[-1], p)*scale >= .05:
            clean.append(p)
    if len(clean) < 2:
        return clean
    length = sum(distance(a, b) for a, b in zip(clean, clean[1:]))
    # Bound memory for unusually long straight strokes.
    spacing = max(1/scale, length/180000)
    out = [clean[0]]
    previous = clean[0]
    carry = 0.0
    for i in range(len(clean)-1):
        b, c = clean[i], clean[i+1]
        a = clean[i-1] if i else replace(b, x=2*b.x-c.x, y=2*b.y-c.y)
        d = clean[i+2] if i+2 < len(clean) else replace(c, x=2*c.x-b.x, y=2*c.y-b.y)
        mx, my, nx, ny = _tangent(a,b,c,d)
        # A sharp user-drawn corner has independent incoming/outgoing tangents.
        if i and sharp_turn((a.x,a.y), (b.x,b.y), (c.x,c.y)):
            mx, my = c.x-b.x, c.y-b.y
        if i+2 < len(clean) and sharp_turn((b.x,b.y), (c.x,c.y), (d.x,d.y)):
            nx, ny = c.x-b.x, c.y-b.y
        steps = max(1, min(16384, math.ceil(distance(b,c)/(spacing*.65))))
        for j in range(1, steps+1):
            t = j/steps
            t2, t3 = t*t, t*t*t
            p = mix(b, c, t)
            p = replace(p, x=(2*t3-3*t2+1)*b.x + (t3-2*t2+t)*mx + (-2*t3+3*t2)*c.x + (t3-t2)*nx,
                        y=(2*t3-3*t2+1)*b.y + (t3-2*t2+t)*my + (-2*t3+3*t2)*c.y + (t3-t2)*ny)
            segment = distance(previous, p)
            if segment > 1e-10:
                while carry+segment >= spacing:
                    f = (spacing-carry)/segment
                    point = mix(previous, p, f)
                    out.append(point)
                    previous = point
                    segment = distance(previous, p)
                    carry = 0.0
                carry += segment
            previous = p
        # Include a deliberate corner exactly, even if it falls between samples.
        if i+2 < len(clean) and sharp_turn((b.x,b.y), (c.x,c.y), (d.x,d.y)):
            if distance(out[-1], c) > 1e-7:
                out.append(c)
            previous, carry = c, 0.0
    if distance(out[-1], clean[-1]) > 1e-7:
        out.append(clean[-1])
    return out


def _radii(points: list[Sample], stroke: Stroke) -> list[float]:
    base = stroke.width
    targets = []
    for i, p in enumerate(points):
        if stroke.brush == "Bút máy":
            a, b = points[max(0,i-1)], points[min(len(points)-1,i+1)]
            direction = math.atan2(b.y-a.y, b.x-a.x)
            nib = math.atan2(p.tilt_y,p.tilt_x) if abs(p.tilt_x)+abs(p.tilt_y)>3 else -.65
            targets.append(base * (.62 + .65*p.pressure) * (.72 + .40*abs(math.sin(direction-nib))) / 2)
        else:
            targets.append(base * (.35 + 1.3*p.pressure) / 2)
    # Forward and backward smoothing removes pressure spikes; clamp each step.
    limit = max(base*.018, 1e-6)
    forward = [targets[0]]
    for i, v in enumerate(targets[1:], 1):
        old = forward[-1]
        step = max(.01, distance(points[i-1], points[i])*stroke.capture_scale)
        alpha = 1 - .75**step
        bound = limit*step
        forward.append(old + max(-bound, min(bound, alpha*(v-old))))
    backward = [forward[-1]]
    for i in range(len(forward)-2, -1, -1):
        v = forward[i]
        old = backward[-1]
        step = max(.01, distance(points[i], points[i+1])*stroke.capture_scale)
        bound = limit*step
        backward.append(old + max(-bound, min(bound, (1-.75**step)*(v-old))))
    return list(reversed(backward))


def _outline_single(stroke: Stroke, scale: float) -> QPainterPath:
    if stroke.brush in ("Bút bi", "Bút chì", "Dạ quang"):
        return _fixed_outline(stroke, scale)
    points = interpolate(stroke.samples, scale)
    result = QPainterPath()
    result.setFillRule(Qt.FillRule.WindingFill)
    if not points:
        return result
    if len(points) == 1:
        r = stroke.width/2
        result.addEllipse(QPointF(points[0].x, points[0].y), r, r)
        return result
    radii = _radii(points, stroke)
    directions = []
    for a, b in zip(points, points[1:]):
        length = max(distance(a,b), 1e-10)
        directions.append((-(b.y-a.y)/length, (b.x-a.x)/length))
    # Each segment is a consistently wound contour. Rounded joins and caps
    # cover reversals without cutting holes in the filled ink.
    normals = []
    for i in range(len(points)):
        if i == 0:
            normals.append(directions[0])
        elif i == len(points)-1:
            normals.append(directions[-1])
        else:
            a, b = directions[i-1], directions[i]
            x, y = a[0]+b[0], a[1]+b[1]
            length = math.hypot(x,y)
            normals.append((x/length,y/length) if length > .2 else b)
    for i, (a, b) in enumerate(zip(points, points[1:])):
        na, nb = normals[i], normals[i+1]
        ra, rb = radii[i], radii[i+1]
        poly = [QPointF(a.x+na[0]*ra,a.y+na[1]*ra), QPointF(a.x-na[0]*ra,a.y-na[1]*ra),
                QPointF(b.x-nb[0]*rb,b.y-nb[1]*rb), QPointF(b.x+nb[0]*rb,b.y+nb[1]*rb)]
        result.addPolygon(QPolygonF(poly))
        result.closeSubpath()
    for i, p in enumerate(points):
        corner = i == 0 or i == len(points)-1
        if not corner:
            a, b = directions[i-1], directions[i]
            corner = a[0]*b[0]+a[1]*b[1] < .80
        if corner:
            result.addEllipse(QPointF(p.x,p.y), radii[i], radii[i])
    return result


def _fixed_outline(stroke: Stroke, scale: float) -> QPainterPath:
    """Keep the centripetal spline as Bézier curves for Qt's rasterizer."""
    points = []
    for p in stroke.samples:
        if not points or distance(points[-1], p)*scale >= .05:
            points.append(p)
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    width = stroke.width * (.9 if stroke.brush == "Bút chì" else 1)
    if not points:
        return path
    if len(points) == 1:
        path.addEllipse(QPointF(points[0].x, points[0].y), width/2, width/2)
        return path
    # Straight, forward-moving input needs no curve construction.
    a, b = points[0], points[-1]
    dx, dy = b.x-a.x, b.y-a.y
    length2 = dx*dx+dy*dy
    last = 0.0
    straight = length2 > 1e-12
    if straight:
        for p in points[1:]:
            projection = ((p.x-a.x)*dx+(p.y-a.y)*dy)/length2
            cross = abs((p.x-a.x)*dy-(p.y-a.y)*dx)
            if projection < last or cross > 1e-7*length2:
                straight = False
                break
            last = projection
    center = QPainterPath(QPointF(a.x, a.y))
    if straight:
        center.lineTo(b.x, b.y)
    else:
        for i in range(len(points)-1):
            b, c = points[i], points[i+1]
            a = points[i-1] if i else replace(b, x=2*b.x-c.x, y=2*b.y-c.y)
            d = points[i+2] if i+2 < len(points) else replace(c, x=2*c.x-b.x, y=2*c.y-b.y)
            mx, my, nx, ny = _tangent(a,b,c,d)
            if i and sharp_turn((a.x,a.y), (b.x,b.y), (c.x,c.y)):
                mx, my = c.x-b.x, c.y-b.y
            if i+2 < len(points) and sharp_turn((b.x,b.y), (c.x,c.y), (d.x,d.y)):
                nx, ny = c.x-b.x, c.y-b.y
            center.cubicTo(b.x+mx/3, b.y+my/3, c.x-nx/3, c.y-ny/3, c.x, c.y)
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroker.setCurveThreshold(max(.005, .1/max(1, scale)))
    path = stroker.createStroke(center)
    path.setFillRule(Qt.FillRule.WindingFill)
    return path


@lru_cache(maxsize=256)
def _stable_chunk(samples: tuple[Sample, ...], brush: str, width: float,
                  capture_scale: float, scale: float) -> QPainterPath:
    return _outline_single(Stroke("chunk", brush, "#000000", width, 0, samples, capture_scale), scale)


def outline(stroke: Stroke, render_scale: float | None = None) -> QPainterPath:
    if stroke.contours:
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.OddEvenFill)
        for contour in stroke.contours:
            if len(contour) >= 3:
                path.addPolygon(QPolygonF([QPointF(x,y) for x,y in contour]))
                path.closeSubpath()
        return path
    # Zooming in retessellates the same spline; stored input remains unchanged.
    scale = max(stroke.capture_scale, render_scale or stroke.capture_scale)
    samples = stroke.samples
    if len(samples) <= 68:
        return _outline_single(stroke, scale)
    # Four context samples on each side preserve the spline at chunk boundaries.
    # Completed chunks are reused while the pen moves; the live tail is rebuilt.
    result = QPainterPath()
    result.setFillRule(Qt.FillRule.WindingFill)
    for start in range(0, len(samples)-1, 64):
        end = min(len(samples), start+65)
        chunk = samples[max(0, start-4):min(len(samples), end+4)]
        if end+4 <= len(samples):
            part = _stable_chunk(chunk, stroke.brush, stroke.width, stroke.capture_scale, scale)
        else:
            part = _outline_single(replace(stroke, samples=chunk), scale)
        result.addPath(part)
    return result


@lru_cache(maxsize=64)
def pencil_texture(color: str) -> QImage:
    rgb = QColor(color)
    rng = np.random.default_rng(824)
    pixels = np.empty((48, 48, 4), dtype=np.uint8)
    pixels[:, :, :3] = [rgb.red(), rgb.green(), rgb.blue()]
    pixels[:, :, 3] = rng.choice([28, 70, 120, 185, 230], (48, 48), p=[.12,.22,.32,.23,.11])
    return QImage(pixels.data, 48, 48, 48*4, QImage.Format.Format_RGBA8888).copy()


def paint_stroke(painter: QPainter, stroke: Stroke, path: QPainterPath):
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if stroke.brush == "Bút chì":
        brush = QBrush(pencil_texture(stroke.color))
    else:
        color = QColor(stroke.color)
        if stroke.brush == "Dạ quang":
            color.setAlpha(83)
        brush = QBrush(color)
    painter.fillPath(path, brush)
    painter.restore()
