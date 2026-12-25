import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import math
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QPointF
from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import QApplication

from kmov_board.brush import StrokeBuilder, _radii, interpolate, outline
from kmov_board.canvas import BoardCanvas
from kmov_board.document import BoardDocument, Page, Sample, Stroke, load_document, save_document
from tests.render_stroke_checks import cases, simulate


class StrokeQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_resampling_in_screen_pixels(self):
        samples = (Sample(0, 0, 0), Sample(100, 0, 1))
        for zoom in (1, 4, 8):
            pts = interpolate(samples, zoom)
            self.assertGreater(len(pts), 90*zoom)
            self.assertTrue(all(math.hypot(b.x-a.x, b.y-a.y)*zoom <= 1.01
                                for a, b in zip(pts, pts[1:])))

    def test_shapes_and_width_limits(self):
        for zoom in (1, 4):
            for _, paths in cases():
                for p in paths:
                    stroke = simulate(p, zoom, True)
                    self.assertFalse(outline(stroke).isEmpty())
            points = tuple(Sample(i, math.sin(i/4), i*.01, i % 2) for i in range(80))
            stroke = Stroke("width", "Bút lông", "#222222", 12, 55, points, zoom)
            radii = _radii(interpolate(points, zoom), stroke)
            self.assertTrue(all(abs(b-a) <= stroke.width*.018+1e-8
                                for a, b in zip(radii, radii[1:])))

    def test_circle_has_no_abrupt_turns(self):
        for zoom in (1, 4):
            stroke = simulate(cases()[0][1][0], zoom, False)
            pts = interpolate(stroke.samples, zoom)
            for a, b, c in zip(pts, pts[1:], pts[2:]):
                ux, uy, vx, vy = b.x-a.x, b.y-a.y, c.x-b.x, c.y-b.y
                turn = abs(math.degrees(math.atan2(ux*vy-uy*vx, ux*vx+uy*vy)))
                self.assertLess(turn, 8)

    def test_round_caps_and_reversal(self):
        samples = (Sample(0,0,0), Sample(20,0,1), Sample(0,0,2), Sample(20,0,3))
        for brush in ("Bút bi", "Bút máy", "Bút lông"):
            s = Stroke("turn", brush, "#222222", 8, 55, samples, 4)
            path = outline(s)
            self.assertTrue(path.contains(QPointF(-1, 0)))
            self.assertTrue(path.contains(QPointF(20, 0)))
            for p in interpolate(samples, 4):
                self.assertTrue(path.contains(QPointF(p.x, p.y)))

    def test_preview_equals_pen_up(self):
        for zoom in (1, 4):
            canvas = BoardCanvas(BoardDocument(True, [Page()]), QUndoStack())
            canvas.resize(800, 600)
            canvas.show()
            canvas.zoom_at(zoom, QPointF(0, 0))
            canvas.pan = QPointF(0, 0)
            canvas.brush = "Bút lông"
            canvas._start(QPointF(100, 100), .5)
            for i in range(1, 50):
                canvas._move(QPointF(100+i*5, 100+18*math.sin(i/7)), .5)
            before = canvas.grab().toImage()
            canvas._end()
            after = canvas.grab().toImage()
            self.assertEqual(before, after, f"Khác hình ảnh sau nhả bút ở {zoom*100}%")
            canvas.close()

    def test_scale_survives_save(self):
        b = StrokeBuilder("Bút máy", "#222222", 4, 55, 4)
        b.add(0, 0, t=0)
        b.add(10, 5, t=.01)
        doc = BoardDocument(True, [Page(strokes=[b.stroke()])])
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "stroke.kmov"
            save_document(doc, f)
            self.assertEqual(load_document(f), doc)


if __name__ == "__main__":
    unittest.main()
