"""Measure cold and settled rendering at several zoom levels."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import json
from pathlib import Path
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QPainter, QUndoStack
from PySide6.QtWidgets import QApplication
from kmov_board.canvas import BoardCanvas
from tests.diagnose import make_document, timed


def main():
    app = QApplication.instance() or QApplication([])
    results = []
    for zoom in (.25, 1, 1.8, 4):
        canvas = BoardCanvas(make_document(5000, curved=True), QUndoStack())
        canvas.resize(800, 600)
        canvas.zoom, canvas.pan = zoom, QPointF()
        image = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
        def frame():
            image.fill(Qt.GlobalColor.white)
            painter = QPainter(image)
            try:
                canvas.render(painter, QPoint())
            finally:
                painter.end()
        frames = []
        for _ in range(1000):
            elapsed, _ = timed(frame)
            frames.append(elapsed)
            if not canvas.tile_pending:
                break
        warm, _ = timed(frame)
        results.append(dict(zoom=zoom, frames=len(frames), max_ms=max(frames),
                            complete_ms=sum(frames), warm_ms=warm,
                            over_33ms=sum(t > 33 for t in frames)))
        canvas.close()
    out = Path("verification/zoom_metrics.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
