"""Measure cached viewport rendering with 10,000 short synthetic strokes."""
import os
import time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import QApplication
from kmov_board.canvas import BoardCanvas
from kmov_board.document import BoardDocument, Page, Sample, Stroke

app = QApplication([])
page = Page()
for i in range(10000):
    x, y = (i % 100)*10, (i // 100)*7
    page.strokes.append(Stroke(str(i), "Bút bi", "#222222", 2.6, 55,
                               (Sample(x, y, 0), Sample(x+6, y+3, .01))))
canvas = BoardCanvas(BoardDocument(True, [page]), QUndoStack())
canvas.resize(1100, 800)
canvas.show()
app.processEvents()
canvas.clear_tiles()
start = time.perf_counter()
canvas.grab()
uncached = time.perf_counter() - start
times = []
for _ in range(20):
    start = time.perf_counter()
    canvas.grab()
    times.append(time.perf_counter() - start)
print(f"Uncached: {uncached*1000:.1f} ms")
print(f"Cached mean: {sum(times)/len(times)*1000:.1f} ms")
canvas.close()
