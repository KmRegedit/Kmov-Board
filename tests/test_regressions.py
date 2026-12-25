import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent, QUndoStack, QImage, QPainter
from PySide6.QtWidgets import QApplication
from kmov_board.canvas import BoardCanvas, Interaction
from kmov_board.document import new_document, save_document, load_document, Sample, Stroke, uid
from kmov_board.tools import PageEdit
from kmov_board.document import Page
from kmov_board.ui import MainWindow


class RegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_reload_view_and_draw_50_times(self):
        canvas = BoardCanvas(new_document("A4 dọc"), QUndoStack())
        canvas.undo_stack.push(PageEdit(canvas, 1, Page()))
        canvas.zoom = 2
        canvas.pan = QPointF(10, 20)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "board.kmov"
            for i in range(50):
                save_document(canvas.snapshot_document(), path)
                canvas.set_document(load_document(path))
                self.assertEqual(canvas.page_index, 1)
                self.assertEqual(canvas.zoom, 2)
                self.assertEqual(canvas.pan, QPointF(10, 20))
                before = len(canvas.page.strokes)
                canvas._start(QPointF(50, 60))
                canvas._move(QPointF(80, 70))
                canvas._end()
                self.assertEqual(len(canvas.page.strokes), before+1)
        canvas.close()

    def test_focus_loss_and_escape_commit_and_reset(self):
        canvas = BoardCanvas(new_document("Bảng vô hạn"), QUndoStack())
        canvas.pan = QPointF()
        canvas._start(QPointF(10, 10))
        canvas.tablet_active = True
        self.app.sendEvent(canvas, QFocusEvent(QEvent.Type.FocusOut))
        self.assertEqual(canvas.interaction, Interaction.IDLE)
        self.assertFalse(canvas.tablet_active)
        self.assertEqual(len(canvas.page.strokes), 1)
        canvas._start(QPointF(20, 20))
        self.app.sendEvent(canvas, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                                            Qt.KeyboardModifier.NoModifier))
        self.assertEqual(canvas.interaction, Interaction.IDLE)
        self.assertEqual(len(canvas.page.strokes), 2)
        canvas.space = True
        canvas._start(QPointF(30, 30))
        self.app.sendEvent(canvas, QEvent(QEvent.Type.WindowDeactivate))
        self.assertFalse(canvas.space)
        self.assertEqual(canvas.interaction, Interaction.IDLE)
        canvas.close()

    def test_backup_and_legacy_file(self):
        doc = new_document("Bảng vô hạn")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "board.kmov"
            save_document(doc, path)
            original = path.read_bytes()
            doc.view = {"page": 0, "zoom": 4, "pan_x": 1, "pan_y": 2}
            save_document(doc, path, keep_backup=True)
            self.assertEqual(Path(str(path)+".bak").read_bytes(), original)
            self.assertEqual(load_document(path).view["zoom"], 4)

    def test_zoom_settles_and_autosave_skips_gesture(self):
        window = MainWindow()
        canvas = window.canvas
        canvas.zoom_at(4)
        self.assertTrue(canvas._zooming)
        canvas._settle_zoom()
        self.assertFalse(canvas._zooming)
        canvas.pan = QPointF()
        canvas._start(QPointF(20, 20))
        window.dirty = True
        window.autosave()
        self.assertFalse(window.io_active)
        canvas.cancel_input()
        window.allow_close = True
        window.close()

    def test_whole_erase_updates_all_tiles_and_undo(self):
        doc = new_document("Bảng vô hạn")
        doc.pages[0].strokes.append(Stroke(uid(), "Bút bi", "#222222", 8, 55,
            (Sample(20, 100, 0), Sample(500, 100, 1))))
        stack = QUndoStack()
        canvas = BoardCanvas(doc, stack)
        canvas.resize(640, 300)
        canvas.pan = QPointF()
        canvas.tool, canvas.whole_erase = "eraser", True
        def render():
            image = QImage(640, 300, QImage.Format.Format_ARGB32_Premultiplied)
            for _ in range(100):
                image.fill(Qt.GlobalColor.white)
                painter = QPainter(image)
                try:
                    canvas.render(painter, QPointF().toPoint())
                finally:
                    painter.end()
                if not canvas.tile_pending:
                    break
            return image.pixelColor(400, 100).lightness()
        self.assertLess(render(), 100)
        canvas._start(QPointF(50, 100))
        canvas._end()
        self.assertGreater(render(), 240)
        stack.undo()
        self.assertLess(render(), 100)
        canvas.close()

    def test_corrupt_file_message(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.kmov"
            path.write_bytes(b"not a KMOV file")
            with self.assertRaisesRegex(ValueError, "bị hỏng"):
                load_document(path)


if __name__ == "__main__":
    unittest.main()
