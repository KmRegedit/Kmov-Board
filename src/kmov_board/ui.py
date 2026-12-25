"""Windows desktop interface for the first KMOV Board stage."""
from __future__ import annotations

from pathlib import Path
import traceback
import logging

from PySide6.QtCore import QObject, QRunnable, QSize, QStandardPaths, QThreadPool, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QUndoStack
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSlider,
    QSpinBox, QVBoxLayout, QWidget, QFileDialog, QCheckBox, QStyle, QStyleOptionButton, QMenu, QScrollArea,
)

from .assets import mark_pixmap, title_font
from .brush import PRESETS, outline, paint_stroke
from .canvas import BoardCanvas, Interaction
from .document import BACKGROUNDS, BRUSHES, PAGE_SIZES, Page, Sample, Stroke, load_document, new_document, save_document
from .tools import BackgroundEdit, PageEdit
from .media_ui import MediaController
from .geometry import SHAPES
from .geometry_ui import GeometryController


STYLE = """
QMainWindow, QWidget#root { background:#FFF7F8; color:#222; }
QWidget { font-family:'Nunito'; font-size:14px; color:#222; }
QFrame#panel { background:white; border:1px solid #F0D3DD; border-radius:18px; }
QLabel#section { font-family:'Baloo 2'; font-size:17px; font-weight:800; color:#8A0A2B; }
QLabel#muted { color:#775D69; font-size:12px; }
QPushButton { background:#FFF0F4; color:#8A0A2B; border:1px solid #EBCBD6;
              border-radius:11px; padding:8px 12px; min-height:22px; font-weight:700; }
QPushButton:hover { background:#FFE1EA; border-color:#E11D48; }
QPushButton:checked { background:#E11D48; color:white; border-color:#E11D48; }
QPushButton:disabled { color:#AB95A0; background:#F8F1F4; border-color:#F0E3E9; }
QComboBox, QSpinBox, QListWidget { background:white; border:1px solid #E9CED8;
                                   border-radius:9px; padding:6px; }
QComboBox::drop-down { border:0; width:22px; }
QComboBox { color:#222; selection-background-color:#E11D48; selection-color:white; }
QComboBox QAbstractItemView { background:white; color:#222; border:1px solid #E9CED8;
    selection-background-color:#E11D48; selection-color:white; outline:0; }
QComboBox QAbstractItemView::item { min-height:25px; padding:4px 8px; color:#222; }
QComboBox QAbstractItemView::item:hover { background:#FFE0E6; color:#222; }
QComboBox QAbstractItemView::item:selected { background:#E11D48; color:white; }
QMenu, QMenuBar, QDialog, QMessageBox, QFileDialog, QInputDialog, QColorDialog {
    background:#FFF7F8; color:#222; }
QMenu { background:white; border:1px solid #E9CED8; padding:4px; }
QMenu::item { padding:7px 22px; background:white; color:#222; }
QMenu::item:selected { background:#FFE0E6; color:#8A0A2B; }
QMenu::separator { height:1px; background:#E9CED8; margin:4px; }
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QTableWidget {
    background:white; color:#222; border:1px solid #E9CED8;
    selection-background-color:#E11D48; selection-color:white; }
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox { padding:5px; border-radius:6px; }
QAbstractItemView { background:white; color:#222; alternate-background-color:#FFF0F4;
    selection-background-color:#E11D48; selection-color:white; }
QScrollArea { background:#FFF7F8; border:0; }
QScrollBar:vertical { background:#F8E6EC; width:12px; margin:0; }
QScrollBar:horizontal { background:#F8E6EC; height:12px; margin:0; }
QScrollBar::handle { background:#D597AA; border-radius:5px; min-width:20px; min-height:20px; }
QScrollBar::handle:hover { background:#E11D48; }
QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QListWidget::item { padding:8px; border-radius:7px; }
QListWidget::item:selected { background:#FFE1EA; color:#8A0A2B; }
QSlider::groove:horizontal { height:5px; background:#F2D7E0; border-radius:2px; }
QSlider::handle:horizontal { width:16px; margin:-6px 0; background:#E11D48; border-radius:8px; }
QCheckBox { spacing:7px; }
QCheckBox::indicator { width:17px; height:17px; border:1px solid #D8AAB9;
                       border-radius:4px; background:white; }
QCheckBox::indicator:checked { background:#E11D48; border-color:#E11D48; }
QStatusBar { background:white; border-top:1px solid #EBCBD6; }
QStatusBar::item { border:0; }
QToolTip { background:#8A0A2B; color:white; border:0; padding:5px; }
"""


class TaskSignals(QObject):
    done = Signal(int, object, str)


class Task(QRunnable):
    def __init__(self, number, fn):
        super().__init__()
        self.number, self.fn, self.signals = number, fn, TaskSignals()

    def run(self):
        try:
            self.signals.done.emit(self.number, self.fn(), "")
        except Exception:
            self.signals.done.emit(self.number, None, traceback.format_exc())


class Header(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(94)
        self.mark = mark_pixmap()
        row = QHBoxLayout(self)
        row.setContentsMargins(22, 10, 22, 19)
        logo = QLabel()
        logo.setPixmap(self.mark.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation))
        row.addWidget(logo)
        brand = QLabel("KMOV BOARD")
        brand.setFont(title_font(24))
        brand.setStyleSheet("color:white;font-family:'Baloo 2';font-size:28px;font-weight:800;")
        row.addWidget(brand)
        line = QFrame()
        line.setFixedSize(1, 34)
        line.setStyleSheet("background:rgba(255,255,255,120);")
        row.addWidget(line)
        subtitle = QLabel("Bảng trắng giảng dạy")
        subtitle.setStyleSheet("color:white; font-weight:700;")
        row.addWidget(subtitle)
        row.addStretch(1)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(7)
        row.addLayout(self.buttons)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            g = QLinearGradient(0, 0, self.width(), 0)
            for pos, color in [(0, "#FF6B81"), (.52, "#E11D48"), (1, "#8A0A2B")]:
                g.setColorAt(pos, QColor(color))
            p.fillRect(self.rect(), g)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawEllipse(int(self.width()*.75), -32, 95, 70)
            p.drawEllipse(int(self.width()*.82), 15, 34, 25)
            wave = QPainterPath()
            wave.moveTo(0, 77)
            wave.cubicTo(self.width()*.25, 99, self.width()*.49, 58, self.width()*.70, 78)
            wave.cubicTo(self.width()*.82, 88, self.width()*.92, 72, self.width(), 82)
            wave.lineTo(self.width(), 94)
            wave.lineTo(0, 94)
            wave.closeSubpath()
            p.fillPath(wave, QColor("#FFF7F8"))


class NibPreview(QWidget):
    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.setFixedHeight(46)

    def paintEvent(self, event):
        import math
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFF0F4"))
            p.drawRoundedRect(self.rect(), 9, 9)
            width = max(10, self.width()-36)
            samples = tuple(Sample(18+width*i/20, 23+3*math.sin(i*math.pi/10), i*.01, .5)
                            for i in range(21))
            stroke = Stroke("nib", self.canvas.brush, self.canvas.color, self.canvas.brush_width, 0, samples)
            paint_stroke(p, stroke, outline(stroke))


class EraseCheckBox(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("white"), 2, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            from PySide6.QtCore import QPointF
            x, y = rect.left(), rect.top()
            path = QPainterPath(QPointF(x+4, y+9))
            path.lineTo(x+7, y+12)
            path.lineTo(x+13, y+5)
            painter.drawPath(path)


def panel():
    w = QFrame()
    w.setObjectName("panel")
    return w


def section(text):
    label = QLabel(text)
    label.setObjectName("section")
    return label


def muted(text):
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    return label


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("KMOV BOARD")
        self.resize(1320, 850)
        self.stack = QUndoStack(self)
        self.stack.setUndoLimit(0)
        self.canvas = BoardCanvas(new_document("Bảng vô hạn"), self.stack)
        self.path: Path | None = None
        self.dirty, self.revision, self.allow_close = False, 0, False
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.jobs, self.job_number, self.io_active = {}, 0, False
        self.after_io = None
        self.recovery = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)) / "recovery.kmov"
        self.actions_by_name = {}
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.header = Header()
        outer.addWidget(self.header)
        self._actions()
        body = QWidget()
        layout = QHBoxLayout(body)
        layout.setContentsMargins(12, 0, 12, 12)
        layout.setSpacing(12)
        outer.addWidget(body, 1)
        self.left = self._left_panel()
        self.right = self._right_panel()
        layout.addWidget(self.left)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.right)
        self._bottom()
        self.media = MediaController(self)
        self.geo = GeometryController(self)
        self.canvas.modelChanged.connect(self._changed)
        self.canvas.pageChanged.connect(lambda _: self.refresh_pages())
        self.canvas.viewChanged.connect(self._view_changed)
        self.stack.canUndoChanged.connect(lambda on: self.actions_by_name["undo"].setEnabled(on))
        self.stack.canRedoChanged.connect(lambda on: self.actions_by_name["redo"].setEnabled(on))
        self._view_changed(self.canvas.zoom)
        self.refresh_pages()
        self._title()
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start(60000)
        QTimer.singleShot(0, self.canvas.fit_page)
        QTimer.singleShot(300, self.offer_recovery)

    def _actions(self):
        specs = [
            ("new", "Mới", "Ctrl+N", self.new_board), ("open", "Mở", "Ctrl+O", self.open_board),
            ("save", "Lưu", "Ctrl+S", self.save_board), ("saveas", "Lưu thành", "Ctrl+Shift+S", self.save_as),
            ("undo", "Hoàn tác", "Ctrl+Z", self.undo_edit), ("redo", "Làm lại", "Ctrl+Y", self.redo_edit),
            ("pen", "Bút", "P", self.use_pen), ("erase", "Tẩy", "E", self.use_eraser),
            ("full", "Toàn màn hình", "F11", self.toggle_fullscreen),
            ("bars", "Ẩn/hiện công cụ", "H", self.toggle_panels),
            ("fit", "Vừa trang", "Ctrl+0", self.canvas.fit_page),
            ("paste", "Dán", "Ctrl+V", lambda: self.media.paste()),
            ("lasso", "Khoanh chọn", "L", lambda: self.geo.select()),
            ("copy", "Sao chép vùng chọn", "Ctrl+C", lambda: self.geo.copy()),
            ("selectall", "Chọn tất cả", "Ctrl+A", lambda: self.geo.all()),
            ("delete", "Xóa vùng chọn", "Delete", lambda: self.geo.delete()),
        ]
        for key, label, shortcut, callback in specs:
            action = QAction(label, self)
            action.setShortcut(shortcut)
            action.triggered.connect(lambda checked=False, fn=callback: fn())
            self.addAction(action)
            self.actions_by_name[key] = action
        self.actions_by_name["undo"].setEnabled(False)
        self.actions_by_name["redo"].setEnabled(False)
        for key in ("new", "open", "save", "undo", "redo", "full"):
            action = self.actions_by_name[key]
            button = QPushButton(action.text())
            button.setStyleSheet("QPushButton{background:rgba(255,255,255,38);color:white;"
                                 "border:1px solid rgba(255,255,255,110);padding:6px 11px;min-height:22px;}"
                                 "QPushButton:hover{background:rgba(255,255,255,70);}"
                                 "QPushButton:disabled{color:rgba(255,255,255,130);}")
            button.setToolTip(action.shortcut().toString())
            button.clicked.connect(action.trigger)
            action.changed.connect(lambda a=action, b=button: b.setEnabled(a.isEnabled()))
            button.setEnabled(action.isEnabled())
            self.header.buttons.addWidget(button)

    def _left_panel(self):
        w = panel()
        w.setFixedWidth(180)
        col = QVBoxLayout(w)
        col.setContentsMargins(12, 14, 12, 14)
        col.setSpacing(7)
        col.addWidget(section("Công cụ"))
        self.brush_buttons = {}
        for name in BRUSHES:
            b = QPushButton(name)
            b.setCheckable(True)
            b.clicked.connect(lambda checked=False, n=name: self.use_brush(n))
            col.addWidget(b)
            self.brush_buttons[name] = b
        self.eraser_button = QPushButton("Tẩy  ·  E")
        self.eraser_button.setCheckable(True)
        self.eraser_button.clicked.connect(self.use_eraser)
        col.addWidget(self.eraser_button)
        self.geometry_button = QPushButton("Hình học")
        menu = QMenu(self.geometry_button)
        for kind, label in SHAPES.items():
            menu.addAction(label).triggered.connect(lambda checked=False, k=kind: self.geo.activate(k))
        menu.addSeparator()
        menu.addAction("Điều chỉnh thước dẫn").triggered.connect(lambda: self.geo.guide())
        menu.addAction("Ẩn thước dẫn").triggered.connect(lambda: self.geo.hide_guide())
        menu.addAction("Laser trình chiếu").triggered.connect(lambda: self.geo.laser())
        self.geometry_button.setMenu(menu)
        col.addWidget(self.geometry_button)
        self.lasso_button = QPushButton("Khoanh chọn · L")
        self.lasso_button.setCheckable(True)
        self.lasso_button.clicked.connect(lambda: self.geo.select())
        col.addWidget(self.lasso_button)
        self.selection_menu = QPushButton("Sửa vùng chọn")
        edit = QMenu(self.selection_menu)
        for label, fn in [
            ("Chọn tất cả", lambda: self.geo.all()),
            ("Xoay theo góc", lambda: self.geo.rotate()),
            ("Đổi kích thước", lambda: self.geo.resize()),
            ("Đổi màu bằng nút Chọn màu", lambda: self.choose_color()),
            ("Sao chép", lambda: self.geo.copy()),
            ("Nhân bản", lambda: self.geo.duplicate()),
            ("Xóa", lambda: self.geo.delete()),
            ("Bỏ chọn", lambda: self.geo.clear()),
        ]:
            edit.addAction(label).triggered.connect(fn)
        self.selection_menu.setMenu(edit)
        col.addWidget(self.selection_menu)
        favorites = QPushButton("Bút yêu thích")
        fav_menu = QMenu(favorites)
        for slot in range(1, 4):
            fav_menu.addAction(f"Dùng bút {slot}").triggered.connect(
                lambda checked=False, n=slot: self.geo.favorite(n))
        fav_menu.addSeparator()
        for slot in range(1, 4):
            fav_menu.addAction(f"Lưu vào bút {slot}").triggered.connect(
                lambda checked=False, n=slot: self.geo.favorite(n, True))
        favorites.setMenu(fav_menu)
        col.addWidget(favorites)
        col.addWidget(muted("Màu mực"))
        self.color_button = QPushButton("Chọn màu")
        self.color_button.clicked.connect(self.choose_color)
        col.addWidget(self.color_button)
        swatches = QHBoxLayout()
        swatches.setSpacing(3)
        for color in ("#222222", "#E11D48", "#2563EB", "#16834A", "#E5A100"):
            b = QPushButton()
            b.setFixedSize(25, 25)
            b.setStyleSheet(f"background:{color};border:1px solid #DDD;border-radius:8px;")
            b.setToolTip(color)
            b.clicked.connect(lambda checked=False, c=color: self.set_color(c))
            swatches.addWidget(b)
        col.addLayout(swatches)
        self.width_label = muted("Độ rộng nét · 3")
        col.addWidget(self.width_label)
        self.width_slider = QSlider(Qt.Orientation.Horizontal)
        self.width_slider.setRange(1, 30)
        self.width_slider.setValue(3)
        self.width_slider.valueChanged.connect(self.change_width)
        col.addWidget(self.width_slider)
        self.nib_preview = NibPreview(self.canvas)
        col.addWidget(self.nib_preview)
        col.addWidget(muted("Độ mượt"))
        smooth = QSlider(Qt.Orientation.Horizontal)
        self.smooth_slider = smooth
        smooth.setRange(0, 100)
        smooth.setValue(55)
        smooth.valueChanged.connect(lambda n: setattr(self.canvas, "smooth", n))
        col.addWidget(smooth)
        self.whole = EraseCheckBox("Tẩy cả nét")
        self.whole.toggled.connect(lambda on: setattr(self.canvas, "whole_erase", on))
        col.addWidget(self.whole)
        self.erase_size_label = muted("Cỡ tẩy · 18")
        col.addWidget(self.erase_size_label)
        self.erase_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.erase_size_slider.setRange(4, 100)
        self.erase_size_slider.setValue(18)
        self.erase_size_slider.valueChanged.connect(self.change_eraser_size)
        col.addWidget(self.erase_size_slider)
        col.addStretch(1)
        self.use_brush("Bút bi")
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(198)
        scroll.setWidget(w)
        return scroll

    def _right_panel(self):
        w = panel()
        w.setFixedWidth(190)
        col = QVBoxLayout(w)
        col.setContentsMargins(12, 14, 12, 14)
        col.addWidget(section("Trang"))
        self.page_list = QListWidget()
        self.page_list.setIconSize(QSize(40, 48))
        self.page_list.currentRowChanged.connect(self._select_page)
        col.addWidget(self.page_list, 1)
        self.add_page_button = QPushButton("+ Thêm trang")
        self.add_page_button.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        self.add_page_button.clicked.connect(self.add_page)
        col.addWidget(self.add_page_button)
        col.addWidget(section("Nền bảng"))
        self.background = QComboBox()
        self.background.addItems(BACKGROUNDS)
        self.background.currentTextChanged.connect(self.change_background)
        col.addWidget(self.background)
        col.addWidget(section("Lớp"))
        self.layer = QLabel("●  Nét vẽ")
        self.layer.setStyleSheet("background:#FFF0F4;color:#8A0A2B;border-radius:9px;padding:9px;font-weight:700;")
        col.addWidget(self.layer)
        self.pdf_menu = QPushButton("PDF và trang")
        menu = QMenu(self.pdf_menu)
        for title, fn in [
            ("Mở PDF", lambda: self.media.choose_pdfs(True)),
            ("Gộp PDF vào bảng", lambda: self.media.choose_pdfs(False)),
            ("Chèn trang trắng", lambda: self.media.page_action("blank")),
            ("Nhân bản trang", lambda: self.media.page_action("duplicate")),
            ("Xóa trang", lambda: self.media.page_action("delete")),
            ("Xoay trang 90°", lambda: self.media.page_action("rotate")),
            ("Cắt trang", lambda: self.media.page_action("crop")),
            ("Di chuyển lên", lambda: self.media.page_action("up")),
            ("Di chuyển xuống", lambda: self.media.page_action("down")),
        ]:
            menu.addAction(title).triggered.connect(fn)
        self.pdf_menu.setMenu(menu)
        col.addWidget(self.pdf_menu)
        self.object_menu = QPushButton("Ảnh và chữ")
        objects = QMenu(self.object_menu)
        for title, fn in [
            ("Chèn ảnh", lambda: self.media.add_image_file()),
            ("Chọn / di chuyển / đổi cỡ", lambda: self.media.select_tool()),
            ("Thêm chữ", lambda: self.media.select_tool("text")),
            ("Che vùng chữ", lambda: self.media.select_tool("cover")),
            ("Tô sáng vùng", lambda: self.media.select_tool("highlight")),
            ("Sửa chữ đã thêm", lambda: self.media.edit_text()),
            ("Cắt ảnh đã chọn", lambda: self.media.crop_selected()),
            ("Xoay đối tượng", lambda: self.media.rotate_selected()),
            ("Khóa / mở khóa", lambda: self.media.lock_selected()),
            ("Xóa đối tượng", lambda: self.media.delete_selected()),
        ]:
            objects.addAction(title).triggered.connect(fn)
        self.object_menu.setMenu(objects)
        col.addWidget(self.object_menu)
        export = QPushButton("Xuất PDF")
        export.clicked.connect(lambda: self.media.export())
        col.addWidget(export)
        return w

    def _bottom(self):
        bar = self.statusBar()
        self.status_label = QLabel("Sẵn sàng")
        bar.addWidget(self.status_label, 1)
        hint = QLabel("Space: kéo  ·  H: thanh công cụ")
        hint.setObjectName("muted")
        bar.addPermanentWidget(hint)
        fit = QPushButton("Vừa trang")
        fit.clicked.connect(self.canvas.fit_page)
        bar.addPermanentWidget(fit)
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(10, 800)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.valueChanged.connect(lambda n: self.canvas.zoom_at(n/100))
        bar.addPermanentWidget(self.zoom_slider)
        self.zoom_label = QLabel("100%")
        bar.addPermanentWidget(self.zoom_label)
        self.page_label = QLabel("1 / 1")
        bar.addPermanentWidget(self.page_label)

    def _view_changed(self, zoom):
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(round(zoom*100))
        self.zoom_slider.blockSignals(False)
        self.zoom_label.setText(f"{round(zoom*100)}%")

    def use_brush(self, name):
        self.mark_geometry_tool(None)
        self.canvas.tool, self.canvas.brush = "pen", name
        for n, b in self.brush_buttons.items():
            b.setChecked(n == name)
        self.eraser_button.setChecked(False)
        self.width_slider.blockSignals(True)
        self.width_slider.setValue(round(PRESETS[name]))
        self.width_slider.blockSignals(False)
        self.change_width(self.width_slider.value())
        self.canvas.setCursor(Qt.CursorShape.CrossCursor)

    def change_eraser_size(self, n):
        self.erase_size_label.setText(f"Cỡ tẩy · {n}")
        self.canvas.eraser_radius = n / 2
        self.canvas.update()

    def undo_edit(self):
        self.canvas._finish_erase()
        self.stack.undo()

    def redo_edit(self):
        self.canvas._finish_erase()
        self.stack.redo()

    def change_width(self, n):
        self.canvas.brush_width = float(n)
        self.width_label.setText(f"Độ rộng nét · {n}")
        self.nib_preview.update()

    def use_pen(self):
        self.use_brush(self.canvas.brush)

    def use_eraser(self):
        self.mark_geometry_tool(None)
        self.canvas.tool = "eraser"
        for b in self.brush_buttons.values():
            b.setChecked(False)
        self.eraser_button.setChecked(True)
        self.canvas.setCursor(Qt.CursorShape.CrossCursor)

    def mark_geometry_tool(self, mode):
        if not hasattr(self, "lasso_button"):
            return
        self.lasso_button.setChecked(mode == "lasso")
        self.geometry_button.setStyleSheet("background:#E11D48;color:white;" if mode in ("geometry", "laser", "guide") else "")
        if mode:
            for button in self.brush_buttons.values():
                button.setChecked(False)
            self.eraser_button.setChecked(False)

    def set_color(self, color):
        self.canvas.color = color
        if self.canvas.tool == "lasso" and hasattr(self.canvas, "selection"):
            self.canvas.selection.recolor(color)
        self.color_button.setText(color.upper())
        self.color_button.setStyleSheet(f"background:{color};color:{'#fff' if QColor(color).lightness()<140 else '#222'};")
        self.nib_preview.update()

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.canvas.color), self, "Chọn màu mực")
        if color.isValid():
            self.set_color(color.name())

    def refresh_pages(self):
        self.page_list.blockSignals(True)
        labels = (["Bảng vô hạn"] if self.canvas.doc.infinite else
                  [f"Trang {i+1}" for i, _ in enumerate(self.canvas.doc.pages)])
        if self.page_list.count() != len(labels) or any(
                self.page_list.item(i).text() != label for i, label in enumerate(labels)):
            self.page_list.clear()
            self.page_list.addItems(labels)
        elif getattr(self, "_page_signature", None) != tuple(id(p) for p in self.canvas.doc.pages):
            for i in range(self.page_list.count()):
                self.page_list.item(i).setIcon(QIcon())
        self._page_signature = tuple(id(p) for p in self.canvas.doc.pages)
        self.page_list.setCurrentRow(self.canvas.page_index)
        self.page_list.blockSignals(False)
        self.add_page_button.setEnabled(not self.canvas.doc.infinite)
        self.add_page_button.setToolTip("Bảng vô hạn không có trang để thêm. Chọn bảng theo trang khi tạo mới."
                                        if self.canvas.doc.infinite else "Thêm một trang vào cuối bảng.")
        self.background.blockSignals(True)
        self.background.setCurrentText(self.canvas.page.background)
        self.background.blockSignals(False)
        self.layer.setText(f"●  Nét vẽ · {len(self.canvas.page.strokes)}")
        self.page_label.setText(f"{self.canvas.page_index+1} / {len(self.canvas.doc.pages)}")
        if hasattr(self, "media"):
            self.media.schedule_thumbnails()

    def _select_page(self, index):
        if index >= 0 and index != self.canvas.page_index:
            self.canvas.set_page(index)

    def add_page(self):
        p = self.canvas.page
        self.stack.push(PageEdit(self.canvas, len(self.canvas.doc.pages), Page(p.width, p.height, p.background)))

    def change_background(self, bg):
        if bg == self.canvas.page.background:
            return
        self.stack.push(BackgroundEdit(self.canvas, self.canvas.page_index, bg))
        if bg in ("Bảng đen", "Bảng xanh") and self.canvas.color == "#222222":
            self.set_color("#FFFFFF")
        self.refresh_pages()

    def toggle_panels(self):
        visible = not self.left.isVisible()
        self.left.setVisible(visible)
        self.right.setVisible(visible)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.header.show()
            self.left.show()
            self.right.show()
        else:
            self.header.hide()
            self.left.hide()
            self.right.hide()
            self.showFullScreen()

    def _changed(self):
        self.dirty = True
        self.revision += 1
        if self.canvas.erase_before is None:
            self.refresh_pages()
        else:
            self.layer.setText(f"●  Nét vẽ · {len(self.canvas.page.strokes)}")
        self._title()

    def _title(self):
        name = self.path.name if self.path else "Bảng chưa lưu"
        self.setWindowTitle(f"{'* ' if self.dirty else ''}{name} — KMOV BOARD")

    def _defer_if_busy(self, callback):
        if self.io_active:
            self.after_io = callback
            self.status_label.setText("Đang hoàn tất tác vụ lưu hoặc mở tệp…")
            return True
        return False

    def _submit(self, fn, callback):
        self.job_number += 1
        number = self.job_number
        job = Task(number, fn)
        self.jobs[number] = (job, callback)
        self.io_active = True
        job.signals.done.connect(self._task_done, Qt.ConnectionType.QueuedConnection)
        try:
            self.pool.start(job)
        except Exception:
            self.jobs.pop(number, None)
            self.io_active = False
            raise

    @Slot(int, object, str)
    def _task_done(self, number, result, error):
        _, callback = self.jobs.pop(number)
        self.io_active = False
        try:
            callback(result, error)
        except Exception:
            logging.exception("Background task completion failed")
            self.canvas.setEnabled(True)
            self.status_label.setText("Không hoàn tất được tác vụ.")
        finally:
            if self.after_io and not self.io_active:
                pending, self.after_io = self.after_io, None
                QTimer.singleShot(0, pending)

    def _remove_recovery(self):
        try:
            self.recovery.unlink(missing_ok=True)
        except OSError:
            pass

    def _confirm_replace(self, callback):
        if not self.dirty:
            callback()
            return
        answer = QMessageBox.question(
            self, "Bảng chưa lưu", "Bạn có muốn lưu thay đổi trước khi tiếp tục?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Save:
            self.save_board(lambda: self._confirm_replace(callback))
        elif answer == QMessageBox.StandardButton.Discard:
            callback()

    def _replace(self, doc, path=None, dirty=False):
        self.canvas.set_document(doc)
        self.path = Path(path) if path else None
        self.dirty = dirty
        self.revision += 1
        self.refresh_pages()
        self._title()

    def new_board(self):
        if self._defer_if_busy(self.new_board):
            return
        self._confirm_replace(self._new_dialog)

    def _new_dialog(self):
        mode, ok = QInputDialog.getItem(self, "Bảng mới", "Chọn kiểu bảng", ["Bảng vô hạn", *PAGE_SIZES], 0, False)
        if ok:
            self._remove_recovery()
            self._replace(new_document(mode))
            self.status_label.setText("Đã tạo bảng mới.")

    def open_board(self):
        if self._defer_if_busy(self.open_board):
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Mở bảng hoặc PDF", "", "KMOV và PDF (*.kmov *.pdf)")
        if filename:
            if Path(filename).suffix.lower() == ".pdf":
                self._confirm_replace(lambda: self.media.import_paths([filename], True))
            else:
                self._confirm_replace(lambda: self._load(filename, False))

    def _load(self, filename, recovery):
        self.canvas.cancel_input()
        self.canvas.setEnabled(False)
        self.status_label.setText("Đang mở bảng…")
        def finished(doc, error):
            self.canvas.setEnabled(True)
            if error:
                QMessageBox.warning(self, "Không mở được bảng", error.splitlines()[-1])
                self.status_label.setText("Mở bảng thất bại.")
                return
            if not recovery:
                self._remove_recovery()
            self._replace(doc, None if recovery else filename, recovery)
            self.status_label.setText("Đã khôi phục bảng." if recovery else "Đã mở bảng.")
        try:
            self._submit(lambda: load_document(filename), finished)
        except Exception:
            self.canvas.setEnabled(True)
            raise

    def save_board(self, on_success=None):
        if self._defer_if_busy(lambda: self.save_board(on_success)):
            return
        if self.path is None:
            self.save_as(on_success)
        else:
            self._save_to(self.path, on_success)

    def save_as(self, on_success=None):
        if self._defer_if_busy(lambda: self.save_as(on_success)):
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Lưu bảng KMOV", str(self.path or "Bang-KMOV.kmov"), "Bảng KMOV (*.kmov)")
        if filename:
            path = Path(filename)
            if path.suffix.lower() != ".kmov":
                path = Path(str(path) + ".kmov")
            self._save_to(path, on_success)

    def _save_to(self, path, on_success):
        self.canvas.cancel_input()
        snap, revision = self.canvas.snapshot_document(), self.revision
        self.status_label.setText("Đang lưu bảng…")
        def finished(_, error):
            if error:
                QMessageBox.warning(self, "Không lưu được bảng", error.splitlines()[-1])
                self.status_label.setText("Lưu bảng thất bại.")
                return
            if self.canvas.doc.id == snap.id:
                self.path = Path(path)
                if self.revision == revision:
                    self.dirty = False
                    self._remove_recovery()
                self._title()
            self.status_label.setText("Đã lưu bảng.")
            if on_success:
                on_success()
        self._submit(lambda: save_document(snap, path), finished)

    def autosave(self):
        if (not self.dirty or self.io_active or self.canvas.interaction != Interaction.IDLE
                or QApplication.activeModalWidget() is not None):
            return
        snap, revision = self.canvas.snapshot_document(), self.revision
        def finished(_, error):
            if error:
                self.status_label.setText("Tự lưu thất bại. Hãy lưu bằng Ctrl+S.")
            elif self.canvas.doc.id == snap.id and self.revision == revision:
                self.status_label.setText("Đã tự lưu bản khôi phục.")
            if self.canvas.doc.id != snap.id or not self.dirty:
                self._remove_recovery()
        self._submit(lambda: save_document(snap, self.recovery, keep_backup=True), finished)

    def offer_recovery(self):
        if self.recovery.exists() and not self.dirty and not self.io_active:
            answer = QMessageBox.question(
                self, "Khôi phục bảng", "Có bản tự lưu từ phiên trước. Bạn muốn khôi phục?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                self._load(self.recovery, True)
            else:
                self._remove_recovery()

    def closeEvent(self, event):
        if self.allow_close:
            self.pool.waitForDone()
            event.accept()
            return
        if self._defer_if_busy(self.close):
            event.ignore()
            return
        if self.dirty:
            event.ignore()
            answer = QMessageBox.question(
                self, "Bảng chưa lưu", "Bạn có muốn lưu thay đổi trước khi đóng?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save)
            if answer == QMessageBox.StandardButton.Save:
                self.save_board(self.close)
            elif answer == QMessageBox.StandardButton.Discard:
                self.allow_close = True
                self._remove_recovery()
                self.close()
            return
        self._remove_recovery()
        self.pool.waitForDone()
        event.accept()
