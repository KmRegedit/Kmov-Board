# Hướng dẫn nghiệm thu

## Giao diện

Chuyển Windows sang chế độ tối, mở KMOV Board và xem danh sách Nền bảng, menu, hộp thoại, tooltip, ô nhập và thanh cuộn. Danh sách có nền trắng, chữ tối, mục đang chọn màu hồng đỏ và chữ trắng.

## Hiệu năng

Chạy `python -m tests.benchmark_zoom800 --output verification/zoom800` trong môi trường đã cài thư viện. Bài đo dùng Qt offscreen, 5.000 nét dày đặc ở mức 800%, khung 800 × 600. Kết quả gồm `metrics.json`, `profile.txt` và `render.prof`. Bài đo vẽ toàn khung và mô phỏng thao tác vẽ, chưa thay thế phép đo với bút cảm ứng thực.

Số đo trên máy phát triển trước sửa có khung tối đa 82,43 ms, 20 khung vượt 33 ms. Lần đo sau sửa đầu tiên đạt 10,53 ms. Khi đo lại bản phát hành, khung tối đa là 8,23 ms, không khung nào vượt 33 ms trong 45 khung đo. Khi vẽ trực tiếp, thời gian tối đa giảm từ 170,55 ms xuống 1,45 ms. Kết quả có thể thay đổi theo máy, độ phân giải và nội dung.

Đã đo thêm PDF 100 trang có trang xoay. Nhập mất khoảng 3 ms, xuất có đóng dấu mất 11,17 giây. Khoảng cách lớn nhất giữa hai nhịp giao diện là 37,81 ms trong bài đo này.

## File và bộ cài

1. Chạy bộ kiểm tra tự động theo README.
2. Tạo bảng, lưu thành `Bảng thử.kmov`, mở lại và vẽ tiếp. Mở một bảng cũ đã sao lưu và kiểm tra nội dung, thứ tự trang và lớp.
3. Mở PDF ngang, PDF xoay và bản scan. Cắt, gộp, thêm chữ và xuất PDF có đóng dấu. Mở lại PDF đã đóng dấu để kiểm tra không đóng chồng dấu.
4. Cài bộ cài trên tài khoản thử. Nhấp đúp file `.kmov` có dấu tiếng Việt trong đường dẫn. Kiểm tra KMOV Board xuất hiện trong Open with của PDF và Windows vẫn giữ lựa chọn mặc định hiện tại.
5. Gỡ cài đặt, kiểm tra lối tắt và đăng ký của KMOV Board đã được gỡ. Việc kiểm tra cài/gỡ trên máy Windows đích cần thực hiện riêng.

## Kết quả bản 1.0.0

- 34 kiểm tra tự động đạt.
- Đã mở và lưu lại một bảng KMOV cũ, dữ liệu đọc lại bằng dữ liệu ban đầu.
- PyInstaller và Inno Setup biên dịch thành công. Ứng dụng đã đóng gói khởi động được trên máy phát triển.
- Chưa kiểm tra cài/gỡ và liên kết file trên một tài khoản Windows sạch. Chưa kiểm tra trực tiếp với bút cảm ứng hoặc chế độ tối của Windows.
