import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QUndoStack
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kmov_board.brush import outline
from kmov_board.canvas import BoardCanvas
from kmov_board.document import Sample, Stroke, new_document, uid, save_document, load_document
from kmov_board.tools import erase_strokes
from kmov_board.ui import MainWindow


def line(y=0, width=10):
    return Stroke(uid(), "Bút bi", "#222222", width, 55,
                  tuple(Sample(x, y, i*.01) for i, x in enumerate(range(0, 101, 5))))


class LiveEraserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def canvas(self, strokes, whole=False):
        doc = new_document("Bảng vô hạn")
        doc.pages[0].strokes.extend(strokes)
        stack = QUndoStack()
        canvas = BoardCanvas(doc, stack)
        canvas.pan = QPointF(0, 0)
        canvas.tool = "eraser"
        canvas.whole_erase = whole
        canvas.eraser_radius = 4
        return canvas, stack

    def test_whole_stroke_on_press_and_fast_move_one_undo(self):
        a, b, c = line(0), line(30), line(60)
        canvas, stack = self.canvas([a, b, c], True)
        canvas._start(QPointF(50, 0))
        self.assertEqual(canvas.page.strokes, [b, c])
        canvas._move(QPointF(50, 80))
        self.assertEqual(canvas.page.strokes, [])
        canvas._end()
        self.assertEqual(stack.count(), 1)
        stack.undo()
        self.assertEqual(canvas.page.strokes, [a, b, c])
        stack.redo()
        self.assertEqual(canvas.page.strokes, [])
        canvas.close()

    def test_point_eraser_live_and_undo(self):
        a = line(width=6)
        canvas, stack = self.canvas([a])
        canvas._start(QPointF(50, 0))
        self.assertEqual(len(canvas.page.strokes), 2)
        self.assertFalse(any(outline(s).contains(QPointF(50, 0)) for s in canvas.page.strokes))
        canvas._move(QPointF(80, 0))
        canvas._end()
        self.assertEqual(stack.count(), 1)
        after = list(canvas.page.strokes)
        stack.undo()
        self.assertEqual(canvas.page.strokes, [a])
        stack.redo()
        self.assertEqual(canvas.page.strokes, after)
        canvas.close()

    def test_edge_and_interior_hole_preserved_on_save(self):
        a = line(width=30)
        removed, added = erase_strokes([(0, a)], [(50, 0)], 4, False)
        self.assertEqual(len(removed), 1)
        pieces = [s for _, s in added]
        self.assertFalse(any(outline(s).contains(QPointF(50, 0)) for s in pieces))
        self.assertTrue(any(outline(s).contains(QPointF(50, 8)) for s in pieces))
        _, edge = erase_strokes([(0, a)], [(50, 13)], 4, False)
        self.assertFalse(any(outline(s).contains(QPointF(50, 13)) for _, s in edge))
        self.assertTrue(any(outline(s).contains(QPointF(50, 0)) for _, s in edge))
        doc = new_document("Bảng vô hạn")
        doc.pages[0].strokes.extend(pieces)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "cut.kmov"
            save_document(doc, path)
            loaded = load_document(path)
        self.assertEqual(doc, loaded)
        self.assertFalse(any(outline(s).contains(QPointF(50, 0)) for s in loaded.pages[0].strokes))

    def test_miss_no_history_and_independent_slider(self):
        a = line(width=6)
        canvas, stack = self.canvas([a])
        canvas._start(QPointF(0, 40))
        canvas._move(QPointF(100, 40))
        canvas._end()
        self.assertEqual(stack.count(), 0)
        self.assertEqual(canvas.page.strokes, [a])
        canvas.close()
        window = MainWindow()
        width = window.canvas.brush_width
        window.erase_size_slider.setValue(42)
        self.assertEqual(window.canvas.eraser_radius, 21)
        self.assertEqual(window.canvas.brush_width, width)
        window.close()

    def test_mouse_events_at_400_percent(self):
        a = line(width=6)
        canvas, stack = self.canvas([a], True)
        canvas.zoom = 4
        canvas.pan = QPointF(0, 200)
        canvas.resize(600, 400)
        canvas.show()
        self.app.processEvents()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(200, 80))
        self.assertEqual(canvas.page.strokes, [a])
        # Offscreen platforms do not reliably move the system cursor.
        move = QMouseEvent(QEvent.Type.MouseMove, QPointF(200, 320), QPointF(200, 320),
                           Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier)
        self.app.sendEvent(canvas, move)
        self.assertEqual(canvas.page.strokes, [])
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(200, 320))
        self.assertEqual(stack.count(), 1)
        stack.undo()
        self.assertEqual(canvas.page.strokes, [a])
        canvas.close()

    def test_disconnected_pieces_are_independent(self):
        a = line(width=10)
        removed, added = erase_strokes([(0, a)], [(40, -20), (60, 20)], 5, False)
        self.assertEqual(len(removed), 1)
        self.assertEqual(len(added), 2)
        pieces = [s for _, s in added]
        removed, _ = erase_strokes(list(enumerate(pieces)), [(10, 0)], 3, True)
        self.assertEqual(len(removed), 1)
        self.assertTrue(outline(removed[0][1]).contains(QPointF(10, 0)))
        self.assertFalse(outline(removed[0][1]).contains(QPointF(90, 0)))


if __name__ == "__main__":
    unittest.main()
