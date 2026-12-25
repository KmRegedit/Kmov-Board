import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QPainter, QUndoStack
from PySide6.QtWidgets import QApplication
from kmov_board.canvas import BoardCanvas
from kmov_board.document import BoardItem, new_document, save_document, load_document, uid
from kmov_board.geometry import SHAPES, ink_shape
from kmov_board.media import export_pdf
from kmov_board.ui import MainWindow
from kmov_board.tools import ItemsEdit


class GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def canvas(self):
        c = BoardCanvas(new_document("Bảng vô hạn"), QUndoStack())
        c.resize(700, 500)
        c.pan = QPointF()
        return c

    def test_shapes_render_save_and_export(self):
        c = self.canvas()
        c.tool = "geometry"
        for n, kind in enumerate(SHAPES):
            c.shape_kind = kind
            c._start(QPointF(20+n*50, 50))
            c._move(QPointF(60+n*50, 110))
            image = QImage(700, 500, QImage.Format.Format_ARGB32_Premultiplied)
            painter = QPainter(image)
            try: c.render(painter, QPoint())
            finally: painter.end()
            c._end()
        self.assertEqual(len(c.page.strokes), len(SHAPES))
        self.assertEqual([s.shape_kind for s in c.page.strokes], list(SHAPES))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"shapes.kmov"
            save_document(c.snapshot_document(), path)
            loaded = load_document(path)
        self.assertEqual(loaded.pages[0].strokes, c.page.strokes)
        self.assertTrue(export_pdf(loaded).startswith(b"%PDF"))
        c.close()

    def test_lasso_transform_undo_and_clipboard(self):
        c = self.canvas()
        s = ink_shape("rect", QPointF(50,50), QPointF(150,120), 3, "#222222")
        c.page.strokes.append(s)
        c.index.add(s, 0)
        c.tool = "lasso"
        c._start(QPointF(35,35))
        for p in (QPointF(170,35), QPointF(170,140), QPointF(35,140), QPointF(35,35)):
            c._move(p)
        c._end()
        self.assertEqual(c.selection.strokes, {s.id})
        before = c.selection.bounds()
        c._start(before.center())
        c._move(before.center()+QPointF(30,20))
        c._end()
        self.assertAlmostEqual(c.selection.bounds().left(), before.left()+30, places=3)
        c.selection.rotate(45)
        c.selection.resize(200,150)
        c.selection.recolor("#E11D48")
        self.assertEqual(c.page.strokes[0].color, "#E11D48")
        self.assertTrue(c.selection.copy())
        self.assertTrue(c.selection.paste())
        self.assertEqual(len(c.page.strokes), 2)
        c.selection.delete()
        self.assertEqual(len(c.page.strokes), 1)
        c.undo_stack.undo()
        self.assertEqual(len(c.page.strokes), 2)
        self.app.clipboard().clear()
        c.close()

    def test_ui_constructs(self):
        w = MainWindow()
        w.geo.activate("ellipse")
        self.assertEqual(w.canvas.tool, "geometry")
        w.geo.select()
        self.assertEqual(w.canvas.tool, "lasso")
        w.use_pen()
        self.assertEqual(w.canvas.tool, "pen")
        w.allow_close = True
        w.close()

    def test_ruler_and_laser_are_transient(self):
        c = self.canvas()
        c.ruler.visible = True
        c.ruler.center = QPointF(200, 150)
        c.tool = "pen"
        c._start(QPointF(100, 136))
        c._move(QPointF(250, 142))
        c._end()
        self.assertEqual(len(c.page.strokes), 1)
        self.assertAlmostEqual(c.page.strokes[0].samples[0].y, 136)
        self.assertAlmostEqual(c.page.strokes[0].samples[-1].y, 136)
        c.tool = "laser"
        c._start(QPointF(40,40)); c._move(QPointF(80,60)); c._end()
        self.assertEqual(len(c.page.strokes), 1)
        self.assertTrue(c.laser_points)
        c.close()

    def test_rotate_text_and_undo(self):
        c = self.canvas()
        item = BoardItem(uid(), "text", 40, 40, 160, 60, text="Đề số 2")
        c.undo_stack.push(ItemsEdit(c, 0, [item]))
        c.tool = "lasso"
        c.selection.set_ids(items=[item.id])
        c.selection.rotate(45)
        self.assertEqual(c.page.items[0].rotation, 45)
        self.assertTrue(export_pdf(c.doc).startswith(b"%PDF"))
        c.undo_stack.undo()
        self.assertEqual(c.page.items[0], item)
        c.close()


if __name__ == "__main__":
    unittest.main()
