# Đóng gói Windows

## Chuẩn bị

Cài Python 3.12 64-bit và Inno Setup 6. Tạo môi trường theo README rồi cài thêm thư viện đóng gói.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\installer\build.ps1
```

## Đầu ra

- `dist/KMOVBoard/` chứa ứng dụng và thư viện đi kèm.
- `dist/installer/KMOVBoard-Setup-1.0.0.exe` là bộ cài.
- `installer/KMOVBoard.iss` định nghĩa bộ cài và liên kết file.

Có thể dùng `-SkipInstaller` để chỉ tạo ứng dụng. Nếu không tìm thấy Inno Setup, truyền `-InnoCompiler` cùng đường dẫn đến `ISCC.exe`.

## Trước khi phát hành

Chạy kiểm tra tự động, thử mở file KMOV và PDF có tên tiếng Việt, sau đó thử cài và gỡ trên máy Windows thử nghiệm. Tải bộ cài lên mục Assets của GitHub Release. Bản 1.0.0 chưa được ký số.
