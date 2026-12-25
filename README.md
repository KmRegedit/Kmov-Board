<p align="center"><img src="assets/svg/logo-kmov.svg" alt="KMOV" width="260"></p>

# KMOV Board

Bảng trắng dành cho giáo viên và học sinh trên Windows. Viết và vẽ trên bảng hoặc PDF, lưu bảng để chỉnh sửa tiếp và xuất PDF có dấu KMOV.

## Tính năng

- Bảng vô hạn, trang A4 và 16:9, nhiều nền bảng, thu phóng và trình chiếu toàn màn hình.
- Bút, tẩy, tô sáng, hình học, thước và khoanh chọn để chỉnh sửa nét.
- Mở, gộp, cắt, xoay, nhân bản, xóa và đổi thứ tự trang PDF.
- Chèn ảnh từ file, kéo thả hoặc dán; di chuyển, đổi cỡ, xoay, cắt và khóa đối tượng. Có thể che vùng chữ PDF rồi thêm chữ mới.
- Lưu bảng dạng `.kmov` để tiếp tục sửa. Xuất PDF với header, footer, watermark và số trang. Có thể tắt đóng dấu khi xuất.
- Tự lưu bản khôi phục và hoàn tác, làm lại trong phiên làm việc.

## Tải và cài đặt

1. Vào **Releases** của dự án và tải `KMOVBoard-Setup-1.0.0.exe` khi bản phát hành đã được đăng. Địa chỉ Releases chính thức [CẦN BỔ SUNG].
2. Mở bộ cài, làm theo hướng dẫn. Bộ cài cài cho tài khoản Windows hiện tại và đăng ký mở file `.kmov`.
3. Mở KMOV Board từ menu Start hoặc nhấp đúp file `.kmov`.

Máy đích cần Windows 10/11 64-bit tương thích x64. Bản đóng gói không yêu cầu cài Python. Cấu hình RAM tối thiểu [CẦN BỔ SUNG].

## Đặt mặc định cho PDF

Nhấp phải một file PDF, chọn **Open with / Mở bằng**, chọn **Choose another app / Chọn ứng dụng khác**, rồi chọn KMOV Board và tùy chọn luôn dùng ứng dụng này nếu Windows hiển thị. Bạn cũng có thể vào **Settings → Apps → Default apps**, tìm `.pdf` và chọn KMOV Board. Bộ cài chỉ thêm ứng dụng vào danh sách mở bằng.

## Phím tắt

| Phím | Chức năng |
| --- | --- |
| P / E / L | Bút / tẩy / khoanh chọn |
| Ctrl+N / Ctrl+O | Tạo bảng / mở bảng hoặc PDF |
| Ctrl+S / Ctrl+Shift+S | Lưu / lưu thành |
| Ctrl+Z / Ctrl+Y | Hoàn tác / làm lại |
| Ctrl+C / Ctrl+V / Ctrl+A | Sao chép / dán / chọn tất cả |
| Delete | Xóa vùng chọn |
| Ctrl+0 | Vừa trang |
| F11 / H | Toàn màn hình / ẩn hiện công cụ |
| Giữ Space và kéo | Di chuyển khung nhìn |

## Câu hỏi thường gặp

**Windows SmartScreen cảnh báo?** Bộ cài tự xây dựng có thể chưa được ký số hoặc chưa có đủ danh tiếng. Kiểm tra nguồn tải và nhà phát hành trước khi chạy. Nếu không xác minh được, hãy dừng và liên hệ người phát hành. Thông tin chữ ký của bản phát hành chính thức [CẦN BỔ SUNG].

**Không thấy KMOV Board trong danh sách mở PDF?** Cài bộ cài của dự án, sau đó mở lại hộp thoại chọn ứng dụng hoặc tìm trong Default apps.

**PDF có mật khẩu không mở được?** Hãy dùng bản PDF mà bạn có quyền mở và đã được giải mã hợp lệ.

**Bảng không mở được?** Giữ lại file gốc và bản `.bak` nếu có. Xem nhật ký tại `%LOCALAPPDATA%\KMOV\Board\logs\board.log` khi báo lỗi.

## Chạy từ mã nguồn

Cài Python 3.12 64-bit trên Windows, sau đó mở PowerShell tại thư mục dự án.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Hoặc chạy `run.bat`. Để chạy kiểm tra tự động:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
.\.venv\Scripts\python.exe -m tests.benchmark_zoom800 --output verification/zoom800
```

Để đóng gói, cài Inno Setup 6 rồi chạy

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\installer\build.ps1
```

Kết quả nằm trong `dist/KMOVBoard/` và `dist/installer/`. Có thể dùng `-SkipInstaller` để chỉ tạo ứng dụng hoặc `-InnoCompiler` để chỉ đường dẫn đến `ISCC.exe`. Xem thêm [hướng dẫn nghiệm thu](docs/verification.md).

## Giấy phép

Giấy phép mã nguồn dự án [CẦN BỔ SUNG]. Giấy phép các font đi kèm nằm trong `assets/fonts/`.
