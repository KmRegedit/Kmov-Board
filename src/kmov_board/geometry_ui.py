"""Geometry tools and selection commands for the board sidebar."""
from PySide6.QtCore import QSettings, Qt
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QInputDialog, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)
from .geometry import SHAPES


class VariationDialog(QDialog):
    def __init__(self, rows=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bảng biến thiên")
        self.resize(620, 300)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.rows = QSpinBox(); self.rows.setRange(2, 8)
        self.cols = QSpinBox(); self.cols.setRange(2, 12)
        initial = rows or [["x", "-∞", "a", "+∞"], ["f'(x)", "+", "0", "-"],
                           ["f(x)", "↗", "Cực trị", "↘"]]
        self.rows.setValue(len(initial)); self.cols.setValue(max(map(len, initial)))
        row.addWidget(QLabel("Hàng")); row.addWidget(self.rows)
        row.addWidget(QLabel("Cột")); row.addWidget(self.cols)
        row.addStretch()
        layout.addLayout(row)
        self.table = QTableWidget(len(initial), self.cols.value())
        for i, values in enumerate(initial):
            for j, value in enumerate(values):
                self.table.setItem(i,j,QTableWidgetItem(str(value)))
        self.table.horizontalHeader().setSectionResizeMode(
            __import__("PySide6.QtWidgets", fromlist=["QHeaderView"]).QHeaderView.ResizeMode.Stretch)
        self.rows.valueChanged.connect(self.table.setRowCount)
        self.cols.valueChanged.connect(self.table.setColumnCount)
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return [[self.table.item(i,j).text() if self.table.item(i,j) else ""
                 for j in range(self.table.columnCount())] for i in range(self.table.rowCount())]


class GeometryController:
    def __init__(self, window):
        self.w, self.c = window, window.canvas

    def activate(self, kind):
        if kind == "variation":
            dialog = VariationDialog(self.c.shape_table, self.w)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            self.c.shape_table = dialog.values()
        self.c.cancel_input()
        self.c.tool, self.c.shape_kind = "geometry", kind
        self.w.mark_geometry_tool("geometry")
        self.w.status_label.setText(SHAPES[kind] + " · Kéo trên bảng. Giữ Shift để khóa hướng hoặc tỉ lệ.")
        self.c.setFocus()

    def select(self):
        self.c.cancel_input()
        self.c.tool = "lasso"
        self.w.mark_geometry_tool("lasso")
        self.w.status_label.setText("Khoanh vùng hoặc nhấn vào nét. Kéo khung, nút xoay hoặc góc đổi cỡ.")
        self.c.setFocus()
        self.c.update()

    def laser(self):
        self.c.cancel_input()
        self.c.tool = "laser"
        self.w.mark_geometry_tool("laser")
        self.w.status_label.setText("Laser trình chiếu · Nét tự mờ và không được lưu.")
        self.c.setFocus()

    def guide(self):
        if not self.c.ruler.visible:
            self.c.ruler.center = self.c.to_world(QPointF(self.c.width()/2, self.c.height()/2))
            self.c.ruler.visible = True
        self.c.cancel_input()
        self.c.tool = "guide"
        self.w.mark_geometry_tool("guide")
        self.w.status_label.setText("Kéo giữa thước để di chuyển, kéo hai đầu để xoay. Chọn bút và vẽ sát mép thước.")
        self.c.setFocus()
        self.c.update()

    def hide_guide(self):
        self.c.ruler.visible = False
        self.c.ruler.drag = None
        if self.c.tool == "guide":
            self.w.use_pen()
        self.c.update()

    def favorite(self, slot, save=False):
        settings = QSettings("KMOV", "Board")
        key = f"favorite/{slot}"
        if save:
            settings.setValue(key, {"brush": self.c.brush, "color": self.c.color,
                                    "width": self.c.brush_width, "smooth": self.c.smooth})
            self.w.status_label.setText(f"Đã lưu bút yêu thích {slot}.")
            return
        defaults = [
            {"brush":"Bút bi","color":"#222222","width":3,"smooth":55},
            {"brush":"Bút máy","color":"#2563EB","width":4,"smooth":55},
            {"brush":"Dạ quang","color":"#E5A100","width":18,"smooth":55},
        ]
        value = settings.value(key, defaults[slot-1])
        self.w.use_brush(value["brush"])
        self.w.set_color(value["color"])
        self.w.width_slider.setValue(round(float(value["width"])))
        self.c.smooth = int(value["smooth"])
        self.w.smooth_slider.setValue(self.c.smooth)

    def all(self):
        self.select()
        self.c.selection.set_ids((s.id for s in self.c.page.strokes),
                                 (i.id for i in self.c.page.items if not i.locked))

    def rotate(self):
        if self.c.selection.bounds().isEmpty(): return
        angle, ok = QInputDialog.getDouble(self.w, "Xoay vùng chọn", "Góc xoay (độ)", 45, -360, 360, 1)
        if ok: self.c.selection.rotate(angle)

    def resize(self):
        r = self.c.selection.bounds()
        if r.isEmpty(): return
        dialog = QDialog(self.w)
        dialog.setWindowTitle("Đổi cỡ vùng chọn")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        w, h = QSpinBox(), QSpinBox()
        for box, value in ((w,r.width()),(h,r.height())):
            box.setRange(1,100000); box.setValue(round(value))
        form.addRow("Rộng",w); form.addRow("Cao",h)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.c.selection.resize(w.value(),h.value())

    def copy(self):
        if self.c.tool == "lasso": self.c.selection.copy()

    def delete(self):
        if self.c.tool == "lasso":
            self.c.selection.delete()
        else:
            self.w.media.delete_selected()

    def duplicate(self):
        if self.c.selection.copy():
            self.c.selection.paste()
            self.select()

    def clear(self):
        self.c.selection.clear()
