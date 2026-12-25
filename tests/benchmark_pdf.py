"""Measure a 100-page import, stamped export and UI heartbeat offscreen."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import json
from pathlib import Path
import time
import fitz
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, QEventLoop, Signal
from PySide6.QtWidgets import QApplication
from kmov_board.document import BoardDocument
from kmov_board.media import import_pdf, export_pdf_isolated, render_pdf


class Signals(QObject):
    finished = Signal(object)


class Work(QRunnable):
    def __init__(self, signals):
        super().__init__()
        self.signals = signals

    def run(self):
        try:
            with fitz.open() as src:
                for i in range(100):
                    p = src.new_page(width=595, height=842)
                    p.insert_text((60, 100), f"Page {i+1}")
                    if i % 2: p.set_rotation(90)
                data = src.tobytes()
            start = time.perf_counter()
            key, pages = import_pdf(data)
            imported = time.perf_counter()
            output = export_pdf_isolated(BoardDocument(False, pages, assets={key: data}))
            exported = time.perf_counter()
            image = render_pdf(output, 99)
            self.signals.finished.emit(dict(pages=len(pages), import_ms=(imported-start)*1000,
                export_ms=(exported-imported)*1000, output_bytes=len(output), preview_ok=not image.isNull()))
        except Exception as exc:
            self.signals.finished.emit({"error": str(exc)})


def main():
    app = QApplication.instance() or QApplication([])
    loop = QEventLoop()
    signals = Signals()
    gaps, result = [], {}
    last = [time.perf_counter()]
    def tick():
        now = time.perf_counter()
        gaps.append((now-last[0])*1000)
        last[0] = now
    def done(value):
        result.update(value)
        loop.quit()
    signals.finished.connect(done)
    timer = QTimer()
    timer.setInterval(16)
    timer.timeout.connect(tick)
    timer.start()
    pool = QThreadPool.globalInstance()
    pool.start(Work(signals))
    loop.exec()
    timer.stop()
    result["max_heartbeat_gap_ms"] = max(gaps, default=0)
    result["heartbeat_samples"] = len(gaps)
    path = Path("verification/pdf_100_metrics.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
