import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QPoint, QRectF, Qt, QStandardPaths
from PySide6.QtGui import QFont, QUndoStack
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kmov_board.assets import install_fonts
from kmov_board.brush import OneEuro, StrokeBuilder, outline
from kmov_board.canvas import BoardCanvas, InkIndex
from kmov_board.document import Sample, Stroke, load_document, new_document, save_document, uid
from kmov_board.tools import PageEdit, StrokeEdit, erase_strokes
from kmov_board.document import Page
from kmov_board.ui import MainWindow, STYLE


def sample_stroke(x=0, y=0):
    return Stroke(uid(), "Bút bi", "#222222", 3, 55,
                  tuple(Sample(x+i*5, y, i*.01, .65) for i in range(21)))


class StageOneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName("KMOV BOARD Tests")
        QStandardPaths.setTestModeEnabled(True)
        install_fonts()
        cls.app.setFont(QFont("Nunito", 10))
        cls.app.setStyleSheet(STYLE)

    def test_filter_and_outline(self):
        f = OneEuro(65)
        self.assertEqual(f.filter(0, 0, 0)[:2], (0, 0))
        x, y, _ = f.filter(20, 10, .02)
        self.assertTrue(0 < x < 20 and 0 < y < 10)
        b = StrokeBuilder("Bút máy", "#123456", 4, 55)
        for i in range(20):
            b.add(i*3, i*2, .2+i*.03, 20, -10)
        self.assertFalse(outline(b.stroke()).isEmpty())

    def test_roundtrip(self):
        doc = new_document("A4 dọc", "Ô ly")
        doc.pages[0].strokes.append(sample_stroke())
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bảng.kmov"
            save_document(doc.snapshot(), path)
            loaded = load_document(path)
        self.assertEqual(doc, loaded)

    def test_eraser_and_undo(self):
        doc = new_document("Bảng vô hạn")
        stroke = sample_stroke()
        doc.pages[0].strokes.append(stroke)
        stack = QUndoStack()
        canvas = BoardCanvas(doc, stack)
        removed, added = erase_strokes([(0, stroke)], [(50, -10), (50, 10)], 4, False)
        self.assertEqual(len(removed), 1)
        self.assertEqual(len(added), 2)
        stack.push(StrokeEdit(canvas, 0, removed, added, "Tẩy"))
        self.assertEqual(len(doc.pages[0].strokes), 2)
        stack.undo()
        self.assertEqual(doc.pages[0].strokes, [stroke])
        stack.redo()
        self.assertEqual(len(doc.pages[0].strokes), 2)
        canvas.close()

    def test_mouse_and_pages(self):
        doc = new_document("A4 dọc")
        stack = QUndoStack()
        canvas = BoardCanvas(doc, stack)
        canvas.resize(800, 700)
        canvas.show()
        canvas.fit_page()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(300, 200))
        QTest.mouseMove(canvas, QPoint(340, 230), delay=10)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(340, 230))
        self.assertEqual(len(doc.pages[0].strokes), 1)
        stack.undo()
        self.assertEqual(len(doc.pages[0].strokes), 0)
        stack.push(PageEdit(canvas, 1, Page()))
        self.assertEqual(canvas.page_index, 1)
        stack.undo()
        self.assertEqual(len(doc.pages), 1)
        canvas.close()

    def test_spatial_index_10000_strokes(self):
        strokes = [sample_stroke((i % 100)*200, (i // 100)*200) for i in range(10000)]
        index = InkIndex(strokes)
        visible = index.query(QRectF(0, 0, 800, 600))
        self.assertTrue(0 < len(visible) < 100)
        self.assertFalse(index.path(visible[0]).isEmpty())

    def test_window_constructs(self):
        window = MainWindow()
        window.show()
        self.app.processEvents()
        window.use_brush("Bút chì")
        self.assertEqual(window.canvas.brush, "Bút chì")
        window.close()

    def test_background_save(self):
        window = MainWindow()
        window.show()
        stroke = sample_stroke(10, 10)
        window.stack.push(StrokeEdit(window.canvas, 0, [], [(0, stroke)], "Vẽ nét"))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "saved.kmov"
            window._save_to(path, None)
            for _ in range(200):
                self.app.processEvents()
                if not window.io_active:
                    break
                QTest.qWait(10)
            self.assertFalse(window.io_active)
            self.assertFalse(window.dirty)
            self.assertEqual(load_document(path).pages[0].strokes, [stroke])
        window.close()


if __name__ == "__main__":
    unittest.main()
