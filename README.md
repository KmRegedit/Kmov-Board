<p align="center"><img src="assets/svg/logo-kmov.svg" alt="KMOV" width="260"></p>

# KMOV Board

Bảng trắng trên Windows dành cho giáo viên và học sinh. Viết, vẽ và chữa bài trực tiếp trên bảng hoặc PDF, lưu lại để chỉnh sửa tiếp và xuất PDF có dấu KMOV.

## Tính năng

- Bảng vô hạn, trang A4 và 16:9, nhiều nền bảng, thu phóng và trình chiếu toàn màn hình.
- Bút, tẩy, tô sáng, hình học, thước và khoanh chọn để chỉnh sửa nét.
- Mở, gộp, cắt, xoay, nhân bản, xóa và đổi thứ tự trang PDF.
- Chèn ảnh từ file, kéo thả hoặc dán; di chuyển, đổi cỡ, xoay, cắt và khóa đối tượng. Có thể che vùng chữ PDF rồi thêm chữ mới.
- Lưu bảng dạng `.kmov` để tiếp tục sửa. Xuất PDF với header, footer, watermark và số trang. Có thể tắt đóng dấu khi xuất.
- Tự lưu bản khôi phục và hoàn tác, làm lại trong phiên làm việc.

## Tải và cài đặt

1. Mở [Releases](https://github.com/KmRegedit/Kmov-Board/releases) và tải bộ cài Windows từ mục **Assets** của bản phát hành. Tên bộ cài 1.0.0 là `KMOVBoard-Setup-1.0.0.exe`.
2. Mở bộ cài và làm theo hướng dẫn. Bộ cài dành cho tài khoản Windows hiện tại và đăng ký mở file `.kmov`.
3. Mở KMOV Board từ menu Start hoặc nhấp đúp file `.kmov`.

Nếu Releases chưa có bộ cài, hãy chờ bản phát hành được đăng. Bản đóng gói dành cho Windows 10/11 64-bit tương thích x64 và không yêu cầu cài Python. Chưa có mức RAM tối thiểu được xác nhận.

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

**Windows SmartScreen cảnh báo?** Bộ cài 1.0.0 được xây dựng chưa ký số. Kiểm tra nguồn tải và nhà phát hành trước khi chạy. Nếu không xác minh được, hãy dừng và liên hệ người phát hành.

**Không thấy KMOV Board trong danh sách mở PDF?** Cài bộ cài của dự án, sau đó mở lại hộp thoại chọn ứng dụng hoặc tìm trong Default apps.

**PDF có mật khẩu không mở được?** Hãy dùng bản PDF mà bạn có quyền mở và đã được giải mã hợp lệ.

**Bảng không mở được?** Giữ lại file gốc và bản `.bak` nếu có. Xem nhật ký tại `%LOCALAPPDATA%\KMOV\Board\logs\board.log` khi báo lỗi.

## Chạy từ mã nguồn

Tải hoặc clone kho dự án, mở PowerShell tại thư mục chứa `main.py` và `requirements.txt`.

Cài Python 3.12 64-bit trên Windows, sau đó mở PowerShell tại thư mục dự án.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Hoặc chạy `run.bat`. Để chạy kiểm tra tự động trong gói mã nguồn đầy đủ

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
.\.venv\Scripts\python.exe -m tests.benchmark_zoom800 --output verification/zoom800
```

Để đóng gói, cài Inno Setup 6 rồi chạy

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\installer\build.ps1
```

Kết quả nằm trong `dist/KMOVBoard/` và `dist/installer/`. Có thể dùng `-SkipInstaller` để chỉ tạo ứng dụng hoặc `-InnoCompiler` để chỉ đường dẫn đến `ISCC.exe`.

Xem [hướng dẫn đóng gói](docs/packaging.md) và [hướng dẫn nghiệm thu](docs/verification.md).

## Cấu trúc dự án

```text
assets/
  fonts/          Font và giấy phép đi kèm
  icons/          Biểu tượng Windows
  svg/            Header, footer và logo
src/kmov_board/   Mã ứng dụng Python
tests/            Kiểm tra và bài đo hiệu năng
installer/        Bộ cài Inno Setup và lệnh đóng gói
docs/             Tài liệu kỹ thuật và số đo
.github/          Quy trình kiểm tra và mẫu báo lỗi
```

Tham khảo [cấu trúc ứng dụng](docs/architecture.md), [hướng dẫn đóng góp](CONTRIBUTING.md) và [lịch sử thay đổi](CHANGELOG.md).

## Giấy phép

Giấy phép cho mã nguồn KMOV Board chưa được công bố. Các font và thư viện đi kèm có giấy phép riêng trong gói phân phối tương ứng.
