"""Check viewport clips against full-page rendering, including rotated crops."""
import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz
from PySide6.QtWidgets import QApplication
from kmov_board.media import import_pdf, render_pdf, rotate_page, crop_page, pdf_region


class PdfRegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        with fitz.open() as doc:
            p = doc.new_page(width=120, height=180)
            for rect, color in (([0, 0, 60, 90], (1, 0, 0)),
                                ([60, 0, 120, 90], (0, 1, 0)),
                                ([0, 90, 60, 180], (0, 0, 1)),
                                ([60, 90, 120, 180], (1, 1, 0))):
                p.draw_rect(fitz.Rect(rect), color=None, fill=color)
            cls.data = doc.tobytes()

    def test_regions(self):
        _, pages = import_pdf(self.data)
        page = pages[0]
        for _ in range(4):
            for current in (page, crop_page(page, (10, 12, 80, 90))):
                full = render_pdf(self.data, 0, current.pdf_clip, current.rotation)
                x, y, w, h = 7, 9, 30, 35
                tile = render_pdf(self.data, 0, pdf_region(current, x, y, w, h), current.rotation)
                expected = full.copy(x, y, w, h)
                self.assertEqual(tile.size(), expected.size())
                for py in range(1, h-1):
                    for px in range(1, w-1):
                        self.assertEqual(tile.pixelColor(px, py), expected.pixelColor(px, py))
            page = rotate_page(page)
