"""Profile dense 5,000-stroke rendering at 800% using the Qt raster backend."""
import argparse
import cProfile
import json
import math
import os
from pathlib import Path
import pstats
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, QPointF, QElapsedTimer, Qt
from PySide6.QtGui import QImage, QPainter, QUndoStack
from PySide6.QtWidgets import QApplication
from kmov_board.canvas import BoardCanvas
from kmov_board.document import Sample, Stroke, new_document, uid


def make_canvas():
    doc = new_document("Bảng vô hạn")
    for i in range(5000):
        x, y = (i%100)*.98, (i//100)*1.45
        samples = tuple(Sample(x+j*.15, y+math.sin(j*1.2+i*.3)*.13, j*.01)
                        for j in range(4))
        doc.pages[0].strokes.append(Stroke(uid(), "Bút bi", "#222222", .25, 55, samples))
    canvas = BoardCanvas(doc, QUndoStack())
    canvas.resize(800, 600)
    canvas.zoom, canvas.pan = 8, QPointF()
    return canvas


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("verification/zoom800"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    canvas = make_canvas()
    image = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
    def frame():
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        try:
            canvas.render(painter, QPoint())
        finally:
            painter.end()
    def measure():
        timer = QElapsedTimer(); timer.start()
        frame()
        return timer.nsecsElapsed()/1e6
    profile = cProfile.Profile()
    profile.runcall(frame)
    profile.dump_stats(str(args.output/"render.prof"))
    with (args.output/"profile.txt").open("w", encoding="utf-8") as stream:
        pstats.Stats(profile, stream=stream).sort_stats("cumulative").print_stats(25)
    frames = [measure() for _ in range(20)]
    for _ in range(1000):
        if not canvas.tile_pending: break
        frames.append(measure())
    canvas.tool = "pen"
    canvas._start(QPointF(100,100))
    live = []
    for i in range(1,41):
        canvas._move(QPointF(100+i*2,100+math.sin(i/5)*10))
        live.append(measure())
    canvas._end()
    result = dict(strokes=5000, zoom=800, frames=len(frames), max_frame_ms=max(frames),
                  over_33ms=sum(t>33 for t in frames), max_live_frame_ms=max(live),
                  live_over_33ms=sum(t>33 for t in live))
    (args.output/"metrics.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2))
    canvas.close()


if __name__ == "__main__":
    main()
