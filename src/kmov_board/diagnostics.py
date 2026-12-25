"""Rotating application log and unhandled exception reporting."""
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import threading


def install_exception_logging():
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    folder = base / "KMOV" / "Board" / "logs"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(folder / "board.log", maxBytes=2_000_000,
                                      backupCount=3, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True,
                        format="%(asctime)s %(levelname)s %(threadName)s %(message)s")
    def main_hook(kind, value, tb):
        logging.critical("Unhandled main-thread exception", exc_info=(kind, value, tb))
        sys.__excepthook__(kind, value, tb)
    def thread_hook(args):
        logging.critical("Unhandled thread exception: %s", args.thread.name if args.thread else "",
                         exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        threading.__excepthook__(args)
    sys.excepthook = main_hook
    threading.excepthook = thread_hook
    logging.info("KMOV BOARD started")
