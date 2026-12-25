"""PDF, image and stamp operations. All PyMuPDF calls share one lock."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor, TimeoutError as FutureTimeout
from copy import deepcopy
from dataclasses import replace
from functools import lru_cache
import math
import multiprocessing
import os
from pathlib import Path
import tempfile
import threading
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import fitz
import resvg_py
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage, QTransform
from .brush import outline
from .document import BoardItem, Page, uid
from .geometry import item_size
from .assets import FONTS, SVG

PDF_LOCK = threading.RLock()
STAMP_MARK = "KMOV_BOARD_STAMP_V1"
_executor = None
_executor_lock = threading.Lock()


def export_pdf_isolated(doc, cancel=None):
    """Run PDF composition outside the GUI process, including native PDF work."""
    global _executor
    with _executor_lock:
        if _executor is None:
            _executor = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
        executor = _executor
    fd, sentinel = tempfile.mkstemp(prefix="kmov-cancel-")
    os.close(fd)
    os.unlink(sentinel)
    future = executor.submit(export_pdf, doc, sentinel)
    def cleanup(_):
        try:
            os.unlink(sentinel)
        except FileNotFoundError:
            pass
    future.add_done_callback(cleanup)
    while True:
        try:
            return future.result(timeout=.1)
        except FutureTimeout:
            if cancel and cancel.is_set():
                Path(sentinel).touch(exist_ok=True)
                future.cancel()
                raise RuntimeError("Đã hủy dựng PDF.")


def _cancelled(cancel):
    return bool(cancel and (os.path.exists(cancel) if isinstance(cancel, str) else cancel.is_set()))


def image_png(image):
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    buf.close()
    return bytes(data)


def import_pdf(data):
    with PDF_LOCK, fitz.open(stream=data, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("PDF có mật khẩu. Hãy mở khóa bằng phần mềm có quyền trước khi nhập.")
        if not len(pdf):
            raise ValueError("PDF không có trang.")
        key = uid()
        stamped = pdf.metadata.get("subject") == STAMP_MARK
        pages = [Page(p.rect.width, p.rect.height, pdf_asset=key, pdf_page=p.number,
                      pdf_stamped=stamped) for p in pdf]
        return key, pages


def _source(pdf, number):
    page = pdf[number]
    if page.rotation:
        page.remove_rotation()
        page = pdf[number]
    return page


def render_pdf(data, number, clip=None, rotation=0, scale=1):
    with PDF_LOCK, fitz.open(stream=data, filetype="pdf") as pdf:
        page = _source(pdf, number)
        rect = fitz.Rect(clip) if clip else page.rect
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, alpha=False)
        image = QImage(pix.samples, pix.width, pix.height, pix.stride,
                       QImage.Format.Format_RGB888).copy()
    return image.transformed(QTransform().rotate(rotation)) if rotation else image


def pdf_region(page, x, y, w, h):
    """Map a rectangle in displayed page coordinates to the PDF source."""
    clip = page.pdf_clip
    if clip is None:
        sw, sh = ((page.height, page.width) if page.rotation % 180
                  else (page.width, page.height))
        clip = (0, 0, sw, sh)
    a, b, c, d = clip
    if page.rotation == 90:
        return (a+y, d-x-w, a+y+h, d-x)
    if page.rotation == 180:
        return (c-x-w, d-y-h, c-x, d-y)
    if page.rotation == 270:
        return (c-y-h, b+x, c-y, b+x+w)
    return (a+x, b+y, a+x+w, b+y+h)


class RenderSignals(QObject):
    ready = Signal(object, object)


class RenderTask(QRunnable):
    def __init__(self, key, data, number, clip, rotation, scale, signals):
        super().__init__()
        self.args = data, number, clip, rotation, scale
        self.key, self.signals = key, signals

    def run(self):
        try:
            result = render_pdf(*self.args)
        except Exception as exc:
            result = str(exc)
        self.signals.ready.emit(self.key, result)


class PdfCache(QObject):
    changed = Signal()
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.signals = RenderSignals(self)
        self.signals.ready.connect(self._ready)
        self.images = OrderedDict()
        self.pending = set()
        self.errors = {}
        self.bytes = 0

    def request(self, asset, data, page, clip=None, rotation=0, scale=1):
        scale = min(16, max(.25, 2**math.ceil(math.log2(max(.25, scale)))))
        key = (asset, page, tuple(clip) if clip else None, rotation, scale)
        if key in self.images:
            self.images.move_to_end(key)
            return self.images[key]
        if key not in self.pending and key not in self.errors:
            self.pending.add(key)
            self.pool.start(RenderTask(key, data, page, clip, rotation, scale, self.signals),
                            10 if scale > .25 else 0)
        return None

    def _ready(self, key, image):
        self.pending.discard(key)
        if isinstance(image, str):
            self.errors[key] = image
        else:
            self.images[key] = image
            self.bytes += image.sizeInBytes()
            while self.bytes > 96*1024*1024 and len(self.images) > 1:
                _, old = self.images.popitem(last=False)
                self.bytes -= old.sizeInBytes()
        self.changed.emit()

    def clear(self):
        self.pool.clear()
        self.pending.clear()
        self.images.clear()
        self.errors.clear()
        self.bytes = 0


def image_for_item(item, assets):
    image = QImage.fromData(assets.get(item.asset, b""))
    if image.isNull():
        return image
    if item.crop:
        x, y, w, h = item.crop
        image = image.copy(round(x*image.width()), round(y*image.height()),
                           max(1, round(w*image.width())), max(1, round(h*image.height())))
    if item.base_width and item.base_height and not image.isNull():
        from PySide6.QtCore import Qt
        ratio = min(4, max(image.width()/item.base_width, image.height()/item.base_height))
        image = image.scaled(max(1,round(item.base_width*ratio)), max(1,round(item.base_height*ratio)),
                             Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if item.rotation:
        image = image.transformed(QTransform().rotate(item.rotation),
                                  __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.TransformationMode.SmoothTransformation)
    return image


def rotate_page(page):
    """Rotate the page and its editable annotations clockwise."""
    h = page.height
    def point(x, y):
        return h-y, x
    strokes = []
    for s in page.strokes:
        samples = tuple(replace(p, x=point(p.x, p.y)[0], y=point(p.x, p.y)[1],
                                tilt_x=-p.tilt_y, tilt_y=p.tilt_x) for p in s.samples)
        contours = tuple(tuple(point(x,y) for x,y in c) for c in s.contours)
        strokes.append(replace(s, samples=samples, contours=contours))
    items = [replace(i, x=h-i.y-i.height, y=i.x, width=i.height, height=i.width,
                     rotation=(i.rotation+90)%360) for i in page.items]
    return replace(page, width=page.height, height=page.width, strokes=strokes,
                   items=items, rotation=(page.rotation+90)%360)


def crop_page(page, rect):
    x, y, w, h = rect
    if w < 1 or h < 1:
        raise ValueError("Vùng cắt quá nhỏ.")
    clip = page.pdf_clip
    if page.pdf_asset:
        # Map the displayed crop back to the unrotated source clip.
        if clip is None:
            sw, sh = (page.height, page.width) if page.rotation % 180 else (page.width, page.height)
            clip = (0, 0, sw, sh)
        a, b, c, d = clip
        if page.rotation == 90:
            clip = (a+y, d-x-w, a+y+h, d-x)
        elif page.rotation == 180:
            clip = (c-x-w, d-y-h, c-x, d-y)
        elif page.rotation == 270:
            clip = (c-y-h, b+x, c-y, b+x+w)
        else:
            clip = (a+x, b+y, a+x+w, b+y+h)
    strokes = [replace(s, samples=tuple(replace(p, x=p.x-x, y=p.y-y) for p in s.samples),
                       contours=tuple(tuple((a-x,b-y) for a,b in c) for c in s.contours))
               for s in page.strokes]
    return replace(page, width=w, height=h, strokes=strokes,
                   items=[replace(i, x=i.x-x, y=i.y-y) for i in page.items], pdf_clip=clip)


def _rgb(color):
    return tuple(int(color[i:i+2], 16)/255 for i in (1,3,5))


def _insert_item(page, item, assets):
    r = fitz.Rect(item.x, item.y, item.x+item.width, item.y+item.height)
    if item.kind == "image":
        image = image_for_item(item, assets)
        if not image.isNull():
            page.insert_image(r, stream=image_png(image), keep_proportion=False)
    elif item.kind in ("cover", "highlight"):
        page.draw_rect(r, color=None, fill=(1,1,1) if item.kind == "cover" else _rgb(item.color),
                       fill_opacity=1 if item.kind == "cover" else .3)
    elif item.kind == "text" and item.text:
        if item.rotation % 90:
            bw, bh = item_size(item)
            with fitz.open() as tmp:
                local = tmp.new_page(width=bw, height=bh)
                _insert_item(local, replace(item, x=0, y=0, width=bw, height=bh, rotation=0), assets)
                page.show_pdf_page(r, tmp, 0, rotate=-item.rotation, keep_proportion=True)
            return
        page.insert_font(fontname="NunitoKMOV", fontfile=str(FONTS/"Nunito.ttf"))
        size = item.font_size
        while size >= 4:
            remaining = page.insert_textbox(r, item.text, fontsize=size, fontname="NunitoKMOV",
                                color=_rgb(item.color), rotate=(360-item.rotation)%360)
            if remaining >= 0:
                break
            size *= .9


def _content_page(out, page, assets, sources):
    target = out.new_page(width=page.width, height=page.height)
    target.draw_rect(target.rect, color=None, fill=(1,1,1), fill_opacity=0)
    if page.pdf_asset:
        source = sources.get(page.pdf_asset)
        if source is None:
            source = fitz.open(stream=assets[page.pdf_asset], filetype="pdf")
            sources[page.pdf_asset] = source
        src = _source(source, page.pdf_page)
        try:
            target.show_pdf_page(target.rect, source, page.pdf_page,
                                 clip=fitz.Rect(page.pdf_clip) if page.pdf_clip else src.rect,
                                 rotate=-page.rotation, keep_proportion=False)
        except ValueError as exc:
            if "nothing to show" not in str(exc):
                raise
    for item in page.items:
        _insert_item(target, item, assets)
    for stroke in page.strokes:
        path = outline(stroke, 2)
        shape = target.new_shape()
        for poly in path.toSubpathPolygons():
            pts = [fitz.Point(p.x(), p.y()) for p in poly]
            if len(pts) >= 3:
                shape.draw_polyline(pts)
        shape.finish(color=None, fill=_rgb(stroke.color), closePath=True,
                     even_odd=bool(stroke.contours), fill_opacity=.325 if stroke.brush == "Dạ quang" else 1)
        shape.commit()
    return target


@lru_cache(maxsize=32)
def _band(kind, width, code, number, total):
    filename = "header-kmov-v5.svg" if kind == "header" else "footer-kmov-v5.svg"
    root = ET.parse(SVG/filename).getroot()
    ns = "{http://www.w3.org/2000/svg}"
    logo = None
    for child in list(root):
        if child.tag == ns+"g":
            logo = deepcopy(child)
            root.remove(child)
        elif child.tag == ns+"text" or child.tag == ns+"style":
            root.remove(child)
    bg = ET.tostring(root, encoding="unicode")
    height = 48 if kind == "header" else 38
    background = resvg_py.svg_to_bytes(svg_string=bg, width=round(width*3), height=height*3)
    if logo is not None:
        logo.attrib.pop("transform", None)
    logo_svg = ET.tostring(logo, encoding="unicode") if logo is not None else ""
    if kind == "header":
        deco = (f'<g transform="translate(12 7) scale(.33)">{logo_svg}</g>'
                f'<text x="54" y="23" font-size="15" font-weight="800">KMOV | Chinh Phục Các Vì Sao</text>'
                f'<text x="55" y="36" font-size="6.8">HỌC CHẮC • LUYỆN SÂU • BỨT PHÁ ĐIỂM SỐ</text>'
                f'<text x="{width-12}" y="35" text-anchor="end" font-size="9">0979 354 038</text>')
    else:
        deco = (f'<g transform="translate(12 12) scale(.20)">{logo_svg}</g>'
                f'<text x="37" y="27" font-size="12">KMOV</text>'
                f'<text x="{width/2}" y="18" text-anchor="middle" font-size="8">{escape(code)}</text>'
                f'<text x="{width/2}" y="29" text-anchor="middle" font-size="8">Hotline: 0979 354 038</text>'
                f'<rect x="{width-91}" y="12" width="79" height="22" rx="7" fill="#8A0A2B"/>'
                f'<text x="{width-51.5}" y="27" text-anchor="middle" font-size="10">Trang {number}/{total}</text>')
    overlay = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
               f'viewBox="0 0 {width} {height}"><g fill="white" font-family="Baloo 2" '
               f'font-weight="700">{deco}</g></svg>')
    foreground = resvg_py.svg_to_bytes(svg_string=overlay, width=round(width*3), height=height*3,
                                  font_files=[str(FONTS/"Baloo2.ttf")], font_family="Baloo 2")
    return background, foreground


@lru_cache(maxsize=16)
def _watermark(opacity):
    root = ET.parse(SVG/"logo-kmov.svg").getroot()
    for child in list(root):
        if child.tag.endswith("metadata"):
            root.remove(child)
        if child.tag.endswith("text"):
            child.set("font-family", "Nunito")
    root.set("opacity", str(opacity))
    svg = ET.tostring(root, encoding="unicode")
    return resvg_py.svg_to_bytes(svg_string=svg, width=510, height=140,
                            font_files=[str(FONTS/"Nunito.ttf")], font_family="Nunito")


def export_pdf(doc, cancel=None):
    with PDF_LOCK:
        content, output = fitz.open(), fitz.open()
        sources = {}
        try:
            for page in doc.pages:
                if _cancelled(cancel):
                    raise RuntimeError("Đã hủy dựng PDF.")
                _content_page(content, page, doc.assets, sources)
            enabled = doc.stamp.get("enabled", True)
            total = len(doc.pages)
            for i, page in enumerate(doc.pages):
                if _cancelled(cancel):
                    raise RuntimeError("Đã hủy dựng PDF.")
                if not enabled or page.pdf_stamped:
                    output.insert_pdf(content, from_page=i, to_page=i)
                    if enabled and page.pdf_stamped and not page.rotation and not page.pdf_clip:
                        dest = output[-1]
                        w, h = dest.rect.width, dest.rect.height
                        for png in _band("footer", w, str(doc.stamp.get("code", "KMOV-001")), i+1, total):
                            dest.insert_image(fitz.Rect(0,h-38,w,h), stream=png, keep_proportion=False)
                    continue
                w, h = (841.89, 595.28) if page.width > page.height else (595.28, 841.89)
                dest = output.new_page(width=w, height=h)
                dest.draw_rect(dest.rect, color=None, fill=(1,1,1))
                region = fitz.Rect(18, 56, w-18, h-46)
                opacity = max(0, min(1, float(doc.stamp.get("watermark", .08))))
                def watermark(alpha):
                    if not alpha:
                        return
                    mark = fitz.open()
                    mp = mark.new_page(width=190, height=190)
                    mp.insert_image(fitz.Rect(10, 72, 180, 118), stream=_watermark(alpha), keep_proportion=True)
                    for row in range(3):
                        for col in range(2):
                            cx = 115 + col*(w-230) + (8 if row % 2 else 0)
                            cy = 165 + row*(h-305)/2
                            rect = fitz.Rect(cx-76, cy-76, cx+76, cy+76)
                            dest.show_pdf_page(rect, mark, 0, rotate=45, overlay=True)
                    mark.close()
                watermark(opacity)
                dest.show_pdf_page(region, content, i, keep_proportion=True)
                if page.pdf_asset:
                    src = sources[page.pdf_asset][page.pdf_page]
                    if src.get_images() and not src.get_text().strip():
                        watermark(min(opacity, .06))
                for kind, rect in (("header", fitz.Rect(0,0,w,48)),
                                   ("footer", fitz.Rect(0,h-38,w,h))):
                    for png in _band(kind, w, str(doc.stamp.get("code", "KMOV-001")),
                                     i+1 if kind == "footer" else 0, total if kind == "footer" else 0):
                        dest.insert_image(rect, stream=png, keep_proportion=False)
            output.set_metadata({"subject": STAMP_MARK if enabled or any(p.pdf_stamped for p in doc.pages) else "",
                                 "creator": "KMOV BOARD"})
            return output.tobytes(garbage=4, deflate=True)
        finally:
            for src in sources.values():
                src.close()
            content.close()
            output.close()
