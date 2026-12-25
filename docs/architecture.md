# Cấu trúc ứng dụng

## Mã nguồn

Mã Python nằm trong `src/kmov_board/`.

| Module | Vai trò |
| --- | --- |
| `ui.py`, `theme.py` | Cửa sổ, hành động và giao diện sáng |
| `canvas.py`, `brush.py` | Khung nhìn, bộ nhớ đệm và nét bút |
| `geometry.py`, `geometry_ui.py`, `ruler.py` | Hình học và thước |
| `selection.py`, `tools.py` | Khoanh chọn, thao tác chỉnh sửa và hoàn tác |
| `document.py` | Mô hình tài liệu và lưu, mở file KMOV |
| `media.py`, `media_ui.py` | Ảnh, PDF, đóng dấu và hộp thoại xuất |
| `assets.py`, `diagnostics.py` | Tài nguyên và nhật ký |

## Tài nguyên và phát hành

- `assets/svg/` chứa hình nền header, footer và logo.
- `assets/fonts/` chứa font và giấy phép đi kèm.
- `assets/icons/` chứa biểu tượng Windows.
- `tests/` chứa kiểm tra tự động và bài đo hiệu năng.
- `installer/` chứa lệnh đóng gói và cấu hình Inno Setup.
- `docs/performance/` lưu số đo từ máy phát triển.

File `.kmov` lưu dữ liệu chỉnh sửa cùng tài nguyên cần thiết. Thay đổi định dạng cần lưu ý khả năng mở file cũ.
