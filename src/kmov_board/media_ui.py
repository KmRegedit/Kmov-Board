"""Controls for editable PDF pages, images and stamped PDF export."""
from dataclasses import replace
from pathlib import Path
import os
import tempfile
import threading
import math

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
    QSpinBox, QVBoxLayout, QWidget)

from .document import BoardDocument, BoardItem, Page, uid
from .media import (crop_page, export_pdf, export_pdf_isolated, image_for_item, image_png, import_pdf,
                    render_pdf, rotate_page)
from .tools import ItemsEdit, PagesEdit
from .geometry import item_size


class CropCanvas(QWidget):
    changed = Signal()
    def __init__(self, image, initial=None):
        super().__init__()
        self.image = image
        self.rect_norm = QRectF(*initial) if initial else QRectF(0, 0, 1, 1)
        self.drag = None
        self.setMinimumSize(420, 300)

    def image_rect(self):
        if self.image.isNull():
            return QRectF()
        size = self.image.size()
        size.scale(self.size().toSize() if hasattr(self.size(), "toSize") else self.size(),
                   Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width()-size.width())/2, (self.height()-size.height())/2,
                      size.width(), size.height())

    def selection(self):
        r, n = self.image_rect(), self.rect_norm
        return QRectF(r.x()+n.x()*r.width(), r.y()+n.y()*r.height(),
                      n.width()*r.width(), n.height()*r.height())

    @staticmethod
    def handles(r):
        return [r.topLeft(), QPointF(r.center().x(), r.top()), r.topRight(),
                QPointF(r.right(), r.center().y()), r.bottomRight(),
                QPointF(r.center().x(), r.bottom()), r.bottomLeft(), QPointF(r.left(), r.center().y())]

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor("#342832"))
            p.drawImage(self.image_rect(), self.image)
            r = self.selection()
            p.setPen(QPen(QColor("#FF6B81"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)
            p.setBrush(QColor("white"))
            for h in self.handles(r):
                p.drawRect(QRectF(h.x()-4, h.y()-4, 8, 8))

    def mousePressEvent(self, event):
        r = self.selection()
        pos = event.position()
        for i, h in enumerate(self.handles(r)):
            if (h-pos).manhattanLength() < 15:
                self.drag = (i, pos, self.rect_norm)
                return
        if r.contains(pos):
            self.drag = (8, pos, self.rect_norm)

    def mouseMoveEvent(self, event):
        if not self.drag:
            return
        mode, start, old = self.drag
        r = self.image_rect()
        if r.isEmpty():
            return
        dx, dy = (event.position().x()-start.x())/r.width(), (event.position().y()-start.y())/r.height()
        if mode == 8:
            self.rect_norm = QRectF(max(0,min(1-old.width(),old.x()+dx)),
                                    max(0,min(1-old.height(),old.y()+dy)), old.width(), old.height())
        else:
            l,t,rr,b = old.left(), old.top(), old.right(), old.bottom()
            if mode in (0,6,7): l = max(0,min(rr-.02,l+dx))
            if mode in (0,1,2): t = max(0,min(b-.02,t+dy))
            if mode in (2,3,4): rr = min(1,max(l+.02,rr+dx))
            if mode in (4,5,6): b = min(1,max(t+.02,b+dy))
            self.rect_norm = QRectF(l,t,rr-l,b-t)
        self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None


class CropDialog(QDialog):
    def __init__(self, image, initial=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cắt khung")
        self.resize(720, 560)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Kéo các điểm ở mép để chọn vùng giữ lại."))
        self.crop = CropCanvas(image, initial)
        layout.addWidget(self.crop, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_rect(self):
        r = self.crop.rect_norm
        return r.x(), r.y(), r.width(), r.height()


class ExportSignals(QObject):
    done = Signal(int, object, object, str)


class ExportTask(QRunnable):
    def __init__(self, generation, doc, page, signals, cancel, data=None):
        super().__init__()
        self.generation, self.doc, self.page, self.signals = generation, doc, page, signals
        self.cancel, self.data = cancel, data

    def run(self):
        try:
            if self.cancel.is_set():
                return
            data = self.data or export_pdf_isolated(self.doc, self.cancel)
            image = render_pdf(data, self.page, scale=1)
            if not self.cancel.is_set():
                self.signals.done.emit(self.generation, data, image, "")
        except Exception as exc:
            if not self.cancel.is_set():
                self.signals.done.emit(self.generation, None, None, str(exc))


class ExportDialog(QDialog):
    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Xuất PDF và xem trước")
        self.resize(780, 760)
        self.doc = doc.snapshot()
        self.generation = 0
        self.data = None
        self.pool = QThreadPool.globalInstance()
        self.signals = ExportSignals()
        self.cancel = threading.Event()
        self.cached_data = self.cached_settings = None
        self.signals.done.connect(self.finished_render)
        layout = QVBoxLayout(self)
        self.enabled = QCheckBox("Đóng dấu KMOV")
        self.enabled.setChecked(bool(doc.stamp.get("enabled", True)))
        layout.addWidget(self.enabled)
        form = QFormLayout()
        self.code = QLineEdit(str(doc.stamp.get("code", "KMOV-001")))
        form.addRow("Mã tài liệu", self.code)
        layout.addLayout(form)
        self.preview = QLabel("Đang dựng bản xem trước…")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(350)
        self.preview.setStyleSheet("background:#F1E5E9;border-radius:12px;")
        layout.addWidget(self.preview, 1)
        row = QHBoxLayout()
        self.page = QSpinBox()
        self.page.setRange(1, len(doc.pages))
        row.addWidget(QLabel("Trang"))
        row.addWidget(self.page)
        row.addWidget(QLabel(f"/ {len(doc.pages)}"))
        row.addStretch()
        self.save = QPushButton("Lưu PDF")
        self.save.setEnabled(False)
        self.save.clicked.connect(self.accept)
        row.addWidget(self.save)
        cancel = QPushButton("Hủy")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        layout.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.render)
        self.enabled.toggled.connect(self.changed)
        self.code.textChanged.connect(self.changed)
        self.page.valueChanged.connect(self.changed)
        self.changed()

    def changed(self, *args):
        self.cancel.set()
        self.cancel = threading.Event()
        self.generation += 1
        self.data = None
        self.save.setEnabled(False)
        self.timer.start(350)

    def render(self):
        snap = self.doc.snapshot()
        snap.stamp.update(enabled=self.enabled.isChecked(), code=self.code.text().strip() or "KMOV-001")
        settings = (snap.stamp["enabled"], snap.stamp["code"])
        cached = self.cached_data if settings == self.cached_settings else None
        self.pending_settings = settings
        self.pool.start(ExportTask(self.generation, snap, self.page.value()-1, self.signals,
                                   self.cancel, cached))

    def finished_render(self, generation, data, image, error):
        if generation != self.generation:
            return
        if error:
            self.preview.setText("Không dựng được PDF. " + error)
            return
        self.data = data
        self.cached_data, self.cached_settings = data, self.pending_settings
        pix = QPixmap.fromImage(image)
        self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        self.save.setEnabled(True)

    def stamp_settings(self):
        return dict(self.doc.stamp, enabled=self.enabled.isChecked(),
                    code=self.code.text().strip() or "KMOV-001")

    def done(self, result):
        self.timer.stop()
        self.cancel.set()
        super().done(result)


def write_pdf(path, data):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".kmov-export-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class MediaController(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.w, self.c = window, window.canvas
        self.source_paths = set()
        self.c.filesDropped.connect(self.dropped)
        self.c.textRequested.connect(self.add_text)
        self.c.itemSelected.connect(self.selection_changed)
        self.thumb_timer = QTimer(self)
        self.thumb_timer.setSingleShot(True)
        self.thumb_timer.timeout.connect(self.thumbnails)
        self.c.pdf_cache.changed.connect(self.schedule_thumbnails)
        window.page_list.verticalScrollBar().valueChanged.connect(self.schedule_thumbnails)
        self.selection_changed()

    def schedule_thumbnails(self, *args):
        self.thumb_timer.start(80)

    def thumbnails(self):
        listing = self.w.page_list
        for i, page in enumerate(self.c.doc.pages):
            if i >= listing.count():
                break
            item = listing.item(i)
            if not listing.viewport().rect().intersects(listing.visualItemRect(item)):
                continue
            if page.pdf_asset and page.pdf_asset in self.c.doc.assets:
                image = self.c.pdf_cache.request(page.pdf_asset, self.c.doc.assets[page.pdf_asset],
                        page.pdf_page, page.pdf_clip, page.rotation, .15)
                if image:
                    item.setIcon(QIcon(QPixmap.fromImage(image)))

    def selection_changed(self):
        item = self.selected()
        if item:
            self.w.status_label.setText("Đã chọn đối tượng" + (" · Đã khóa" if item.locked else ""))

    def choose_pdfs(self, replace_doc=False):
        names, _ = QFileDialog.getOpenFileNames(self.w, "Mở hoặc gộp PDF", "", "PDF (*.pdf)")
        if names:
            if replace_doc:
                self.w._confirm_replace(lambda: self.import_paths(names, True))
            else:
                self.import_paths(names)

    def import_paths(self, names, replace_doc=False):
        if self.w._defer_if_busy(lambda: self.import_paths(names, replace_doc)):
            return
        self.c.cancel_input()
        def load():
            result = []
            for name in names:
                data = Path(name).read_bytes()
                key, pages = import_pdf(data)
                result.append((key, data, pages))
            return result
        def done(result, error):
            if error:
                QMessageBox.warning(self.w, "Không mở được PDF", error.splitlines()[-1])
                return
            assets = {key: data for key, data, _ in result}
            pages = [p for _, _, group in result for p in group]
            self.source_paths.update(str(Path(n).resolve()).casefold() for n in names)
            if replace_doc:
                self.w._replace(BoardDocument(False, pages, assets=assets), dirty=True)
            else:
                self.c.doc.assets.update(assets)
                existing = list(self.c.doc.pages)
                if self.c.doc.infinite and not existing[0].strokes and not existing[0].items:
                    existing = []
                self.c.undo_stack.push(PagesEdit(self.c, existing+pages, len(existing), "Gộp PDF", infinite=False))
            self.schedule_thumbnails()
        self.w._submit(load, done)

    def dropped(self, names):
        pdfs = [n for n in names if Path(n).suffix.lower() == ".pdf"]
        if pdfs:
            self.import_paths(pdfs)
        for name in names:
            if Path(name).suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff"):
                self.add_image_file(name)

    def insert_item(self, item):
        self.c.selected_item = item.id
        self.c.undo_stack.push(ItemsEdit(self.c, self.c.page_index, [*self.c.page.items, item], "Chèn đối tượng"))
        self.select_tool()

    def add_image_file(self, name=None):
        if not name:
            name, _ = QFileDialog.getOpenFileName(self.w, "Chèn ảnh", "", "Ảnh (*.png *.jpg *.jpeg *.bmp *.webp *.gif *.tif *.tiff)")
        if name:
            try:
                self.add_image(QImage(name))
            except OSError as exc:
                QMessageBox.warning(self.w, "Không mở được ảnh", str(exc))

    def add_image(self, image):
        if image.isNull():
            QMessageBox.warning(self.w, "Không mở được ảnh", "Định dạng ảnh không được hỗ trợ.")
            return
        key = uid()
        self.c.doc.assets[key] = image_png(image)
        scale = min(self.c.page.width*.65/image.width(), self.c.page.height*.65/image.height(), 1)
        w, h = image.width()*scale, image.height()*scale
        self.insert_item(BoardItem(uid(), "image", (self.c.page.width-w)/2, (self.c.page.height-h)/2,
                                   w, h, asset=key))

    def paste(self):
        if self.c.selection.paste():
            self.w.geo.select()
            return
        mime = QApplication.clipboard().mimeData()
        if mime.hasImage():
            self.add_image(QApplication.clipboard().image())
        elif mime.hasUrls():
            self.dropped([u.toLocalFile() for u in mime.urls() if u.isLocalFile()])
        elif mime.hasText():
            self.add_text(QPointF(self.c.page.width*.2, self.c.page.height*.2), mime.text())

    def select_tool(self, tool="select"):
        self.c.cancel_input()
        self.c.tool = tool
        self.w.mark_geometry_tool(None)
        self.c.setFocus()
        self.c.update()

    def add_text(self, pos, initial=""):
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getMultiLineText(self.w, "Thêm chữ", "Nội dung", initial)
        if ok and text:
            size, ok = QInputDialog.getInt(self.w, "Cỡ chữ", "Cỡ chữ", 18, 6, 120)
            if ok:
                self.insert_item(BoardItem(uid(), "text", pos.x(), pos.y(),
                    min(260, self.c.page.width), max(50, size*3), text=text, font_size=size,
                    color=self.c.color))

    def selected(self):
        return next((i for i in self.c.page.items if i.id == self.c.selected_item), None)

    def change_selected(self, **kwargs):
        item = self.selected()
        if not item:
            return
        items = [replace(i, **kwargs) if i.id == item.id else i for i in self.c.page.items]
        self.c.undo_stack.push(ItemsEdit(self.c, self.c.page_index, items))

    def delete_selected(self):
        item = self.selected()
        if item and not item.locked:
            self.c.undo_stack.push(ItemsEdit(self.c, self.c.page_index,
                [i for i in self.c.page.items if i.id != item.id], "Xóa đối tượng"))
            self.c.selected_item = None
            self.c.update()

    def lock_selected(self):
        item = self.selected()
        if item: self.change_selected(locked=not item.locked)

    def rotate_selected(self):
        item = self.selected()
        if item and not item.locked:
            cx, cy = item.x+item.width/2, item.y+item.height/2
            self.change_selected(rotation=(item.rotation+90)%360, x=cx-item.height/2,
                                 y=cy-item.width/2, width=item.height, height=item.width)

    def edit_text(self):
        from PySide6.QtWidgets import QInputDialog
        item = self.selected()
        if item and item.kind == "text" and not item.locked:
            text, ok = QInputDialog.getMultiLineText(self.w, "Sửa chữ", "Nội dung", item.text)
            if ok: self.change_selected(text=text)

    def crop_selected(self):
        item = self.selected()
        if not item or item.kind != "image" or item.locked:
            return
        image = QImage.fromData(self.c.doc.assets.get(item.asset, b""))
        dialog = CropDialog(image, item.crop, self.w)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            crop = dialog.result_rect()
            old = item.crop or (0, 0, 1, 1)
            sx, sy = crop[2]/old[2], crop[3]/old[3]
            bw, bh = item_size(item)
            bw, bh = max(2, bw*sx), max(2, bh*sy)
            a = math.radians(item.rotation)
            w = abs(bw*math.cos(a))+abs(bh*math.sin(a))
            h = abs(bw*math.sin(a))+abs(bh*math.cos(a))
            self.change_selected(crop=crop, width=w, height=h, base_width=bw, base_height=bh,
                x=item.x+(item.width-w)/2, y=item.y+(item.height-h)/2)

    def page_action(self, action):
        pages = list(self.c.doc.pages)
        i = self.c.page_index
        if action == "rotate":
            pages[i] = rotate_page(pages[i])
        elif action == "duplicate":
            p = pages[i]
            pages.insert(i+1, replace(p, strokes=[replace(s,id=uid()) for s in p.strokes],
                                      items=[replace(o,id=uid()) for o in p.items]))
            i += 1
        elif action == "blank":
            p = pages[i]
            pages.insert(i+1, Page(p.width,p.height))
            i += 1
        elif action == "delete":
            if len(pages) <= 1: return
            pages.pop(i)
            i = min(i, len(pages)-1)
        elif action in ("up", "down"):
            j = i + (-1 if action == "up" else 1)
            if not 0 <= j < len(pages): return
            pages[i], pages[j] = pages[j], pages[i]
            i = j
        elif action == "crop":
            snap = replace(self.c.doc.snapshot(), pages=[pages[i]], stamp={"enabled": False})
            try:
                image = render_pdf(export_pdf(snap), 0, scale=.8)
            except Exception as exc:
                QMessageBox.warning(self.w, "Không xem được trang", str(exc))
                return
            dialog = CropDialog(image, parent=self.w)
            if dialog.exec() != QDialog.DialogCode.Accepted: return
            x,y,w,h = dialog.result_rect()
            p = pages[i]
            pages[i] = crop_page(p, (x*p.width,y*p.height,w*p.width,h*p.height))
        self.c.undo_stack.push(PagesEdit(self.c, pages, i))
        self.schedule_thumbnails()

    def export(self):
        self.c.cancel_input()
        dialog = ExportDialog(self.c.snapshot_document(), self.w)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.data:
            return
        name, _ = QFileDialog.getSaveFileName(self.w, "Lưu PDF", "KMOV-xuat.pdf", "PDF (*.pdf)")
        if not name: return
        if not name.lower().endswith(".pdf"): name += ".pdf"
        if str(Path(name).resolve()).casefold() in self.source_paths:
            if QMessageBox.question(self.w, "Ghi đè PDF gốc", "Bạn có muốn ghi đè PDF gốc không?") != QMessageBox.StandardButton.Yes:
                return
        settings, data = dialog.stamp_settings(), dialog.data
        if settings != self.c.doc.stamp:
            self.c.doc.stamp = settings
            self.c.document_changed()
        def done(_, error):
            if error: QMessageBox.warning(self.w, "Không lưu được PDF", error.splitlines()[-1])
            else: self.w.status_label.setText("Đã xuất PDF.")
        if self.w._defer_if_busy(self.export): return
        self.w._submit(lambda: write_pdf(name, data), done)
