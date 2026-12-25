"""Reproducible local performance and input diagnostic for KMOV BOARD."""
import argparse
import cProfile
import json
import logging
import os
from pathlib import Path
import pstats
import tempfile
import time
import ctypes
import math

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QElapsedTimer, QPointF, Qt, QEvent
from PySide6.QtGui import QFocusEvent, QImage, QPainter, QUndoStack
from PySide6.QtWidgets import QApplication

from kmov_board.canvas import BoardCanvas
from kmov_board.document import Sample, Stroke, new_document, uid, save_document, load_document


def timed(fn):
    timer = QElapsedTimer()
    timer.start()
    result = fn()
    return timer.nsecsElapsed() / 1e6, result


def working_set_bytes():
    if os.name != "nt":
        return None
    try:
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "peak_ws", "ws", "peak_paged", "paged", "peak_nonpaged",
                    "nonpaged", "pagefile", "peak_pagefile")]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return counters.ws
    except (AttributeError, OSError):
        pass
    return None


def make_document(count, curved=False):
    doc = new_document("Bảng vô hạn")
    for i in range(count):
        x, y = 10 + (i % 100) * 24, 10 + (i // 100) * 16
        doc.pages[0].strokes.append(Stroke(uid(), "Bút bi", "#222222", 3, 55,
            tuple(Sample(x+j*4, y+(3*math.sin(j*1.4+i*.37) if curved else 0), j*.01)
                  for j in range(4))))
    return doc


def run(output, seconds, cycles, curved=False):
    output.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=output / "diagnostic.log", filemode="w", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", force=True)
    app = QApplication.instance() or QApplication([])
    doc = make_document(5000, curved)
    stack = QUndoStack()
    build_ms, canvas = timed(lambda: BoardCanvas(doc, stack))
    canvas.resize(800, 600)
    canvas.pan = QPointF(0, 0)
    canvas.tool = "eraser"
    image = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
    def frame():
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        try:
            canvas.render(painter, QPointF().toPoint())
        finally:
            painter.end()
    profile = cProfile.Profile()
    profile.enable()
    first_ms, _ = timed(lambda: canvas._start(QPointF(15, 10)))
    profile.disable()
    profile.dump_stats(str(output / "first_erase.prof"))
    with (output / "first_erase_profile.txt").open("w", encoding="utf-8") as f:
        pstats.Stats(profile, stream=f).sort_stats("cumulative").print_stats(30)
    canvas._end()
    cold_ms, _ = timed(frame)
    cold_frames = [cold_ms]
    while canvas.tile_pending and len(cold_frames) < 1000:
        elapsed, _ = timed(frame)
        cold_frames.append(elapsed)
    warm_ms, _ = timed(frame)
    frame_times = []
    for i in range(20):
        elapsed, _ = timed(frame)
        frame_times.append(elapsed)
    cycles_ok = 0
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "cycle.kmov"
        for i in range(cycles):
            canvas.tool = "pen"
            canvas._start(QPointF(50, 50))
            canvas._move(QPointF(70, 60))
            canvas._end()
            save_document(canvas.doc.snapshot(), path)
            canvas.set_document(load_document(path))
            canvas.pan = QPointF(0, 0)
            before = len(canvas.page.strokes)
            canvas.tool = "pen"
            canvas._start(QPointF(30, 30))
            canvas._move(QPointF(45, 35))
            canvas._end()
            if len(canvas.page.strokes) == before+1:
                cycles_ok += 1
        started = time.monotonic()
        iterations = 0
        stress_frames = []
        memory_start = working_set_bytes()
        logging.info("Cycle test finished: %s/%s; cold %.2f ms; first erase %.2f ms",
                     cycles_ok, cycles, cold_ms, first_ms)
        while time.monotonic()-started < seconds:
            canvas.tool = "pen"
            canvas._start(QPointF(40, 40))
            canvas._move(QPointF(60, 45))
            canvas._end()
            canvas.tool = "eraser"
            canvas._start(QPointF(45, 35))
            canvas._move(QPointF(45, 55))
            canvas._end()
            canvas.zoom_at(.25 if iterations % 2 else 4)
            app.sendEvent(canvas, QFocusEvent(QEvent.Type.FocusOut))
            app.sendEvent(canvas.window(), QEvent(QEvent.Type.WindowDeactivate))
            app.processEvents()
            iterations += 1
            if iterations % 25 == 0:
                elapsed, _ = timed(frame)
                stress_frames.append(elapsed)
            if iterations % 100 == 0:
                logging.info("Stress iteration %s, elapsed %.1f s, working set %s",
                             iterations, time.monotonic()-started, working_set_bytes())
            time.sleep(.2)
        memory_end = working_set_bytes()
    report = dict(strokes=5000, geometry="curved" if curved else "straight",
                  index_build_ms=build_ms, first_erase_profiled_ms=first_ms,
                  cold_render_ms=cold_ms, warm_render_ms=warm_ms,
                  cold_complete_ms=sum(cold_frames), cold_frames=len(cold_frames),
                  max_cold_frame_ms=max(cold_frames),
                  max_render_ms=max(frame_times), cycles_ok=cycles_ok, cycles=cycles,
                  stress_seconds=seconds, stress_iterations=iterations,
                  sampled_stress_frames=len(stress_frames),
                  max_sampled_stress_frame_ms=max(stress_frames, default=None),
                  sampled_frames_over_33ms=sum(t > 33 for t in stress_frames),
                  working_set_start_bytes=memory_start, working_set_end_bytes=memory_end,
                  real_tablet_and_alt_tab="chưa kiểm tra")
    (output / "metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    logging.info("Metrics: %s", report)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    canvas.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("verification/diagnostics"))
    parser.add_argument("--seconds", type=float, default=0)
    parser.add_argument("--cycles", type=int, default=50)
    parser.add_argument("--curved", action="store_true")
    args = parser.parse_args()
    run(args.output, args.seconds, args.cycles, args.curved)
