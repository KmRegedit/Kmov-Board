import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import unittest

import fitz
from PySide6.QtGui import QColor, QImage, QUndoStack
from PySide6.QtWidgets import QApplication
from kmov_board.canvas import BoardCanvas
from kmov_board.document import BoardDocument, BoardItem, Sample, Stroke, uid, save_document, load_document
from kmov_board.media import (import_pdf, export_pdf, render_pdf, image_png, rotate_page, crop_page)
from kmov_board.tools import ItemsEdit, PagesEdit


def sample_pdf(count=2):
    with fitz.open() as pdf:
        for i in range(count):
            p = pdf.new_page(width=595, height=842)
            p.insert_text((60, 100), f"Source page {i+1}")
            if i % 2:
                p.set_rotation(90)
        return pdf.tobytes()


class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_roundtrip_editable_assets_and_order(self):
        data = sample_pdf()
        key, pages = import_pdf(data)
        img = QImage(30, 20, QImage.Format.Format_RGB32)
        img.fill(QColor("#E11D48"))
        image_key = uid()
        pages[0].items.extend([
            BoardItem(uid(), "image", 10, 20, 30, 20, asset=image_key, crop=(0, 0, .8, 1)),
            BoardItem(uid(), "text", 40, 60, 200, 40, text="Đề số 2"),
        ])
        pages[0].strokes.append(Stroke(uid(), "Bút bi", "#222222", 3, 55,
                                       (Sample(10, 10, 0), Sample(80, 80, 1))))
        doc = BoardDocument(False, list(reversed(pages)), assets={key: data, image_key: image_png(img)})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"test.kmov"
            save_document(doc, path)
            loaded = load_document(path)
        self.assertEqual(doc, loaded)
        self.assertEqual(loaded.assets[key], data)
        self.assertFalse(render_pdf(export_pdf(loaded), 0).isNull())

    def test_rotate_crop_and_stamped_reimport(self):
        data = sample_pdf()
        key, pages = import_pdf(data)
        rotated = rotate_page(pages[0])
        cropped = crop_page(rotated, (20, 30, rotated.width-40, rotated.height-60))
        doc = BoardDocument(False, [cropped, pages[1]], assets={key: data})
        stamped = export_pdf(doc)
        with fitz.open(stream=stamped, filetype="pdf") as pdf:
            self.assertEqual(len(pdf), 2)
            self.assertIn("KMOV_BOARD_STAMP", pdf.metadata["subject"])
        k2, p2 = import_pdf(stamped)
        self.assertTrue(all(p.pdf_stamped for p in p2))
        again = export_pdf(BoardDocument(False, p2, assets={k2: stamped}))
        with fitz.open(stream=again, filetype="pdf") as pdf:
            self.assertEqual(len(pdf), 2)
            self.assertAlmostEqual(pdf[0].rect.width, p2[0].width, places=2)

    def test_hundred_pages_and_page_undo(self):
        data = sample_pdf(100)
        key, pages = import_pdf(data)
        self.assertEqual(len(pages), 100)
        doc = BoardDocument(False, pages, assets={key: data}, stamp={"enabled": False})
        stack = QUndoStack()
        canvas = BoardCanvas(doc, stack)
        stack.push(PagesEdit(canvas, list(reversed(pages)), 0))
        self.assertEqual(canvas.page.pdf_page, 99)
        stack.undo()
        self.assertEqual(canvas.page.pdf_page, 0)
        stack.push(ItemsEdit(canvas, 0, [BoardItem(uid(), "highlight", 5, 5, 40, 12, color="#FFE34A")]))
        stack.undo()
        self.assertFalse(canvas.page.items)
        with fitz.open(stream=export_pdf(doc), filetype="pdf") as out:
            self.assertEqual(len(out), 100)
        canvas.close()


if __name__ == "__main__":
    unittest.main()
