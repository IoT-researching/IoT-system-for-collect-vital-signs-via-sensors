# BÁO CÁO KIỂM THỬ D9 – BỔ SUNG METADATA VÀO JSON

## 1. Mục tiêu

Bổ sung các trường metadata vào gói dữ liệu JSON do ESP32 mô phỏng phát ra, nhằm hỗ trợ nhận diện thiết bị, phân biệt các phiên khởi động và quản lý thứ tự gói dữ liệu.

## 2. Nội dung thực hiện

Chương trình ESP32 được bổ sung các trường:

- `schema_version`: Phiên bản cấu trúc dữ liệu, hiện tại là `1.0`.
- `device_id`: Mã định danh thiết bị, sử dụng `esp32_tv2`.
- `boot_id`: Mã định danh phiên khởi động, được tạo khi ESP32 khởi động.
- `sequence`: Số thứ tự gói dữ liệu.
- `uptime_ms`: Thời gian hoạt động của ESP32 tính bằng mili giây.

Các trường dữ liệu PPG gồm `case`, `fs`, `sample_count`, `red` và `ir` tiếp tục được duy trì.

## 3. Kết quả kiểm thử

Tiến hành chạy chương trình trên Wokwi với 5 trường hợp:

1. Clean 60 bpm.
2. Clean 75 bpm.
3. Clean 90 bpm.
4. Noisy 75 bpm.
5. No Finger.

Cả 5 trường hợp đều có thông báo `[VALIDATE] Data is valid`, xuất đầy đủ JSON từ `JSON_BEGIN` đến `JSON_END` và có đủ hai mảng dữ liệu RED, IR.

Kết quả kiểm tra metadata:

- Cả 5 trường hợp đều sử dụng `schema_version = 1.0`.
- `device_id` thống nhất là `esp32_tv2`.
- `boot_id` thay đổi giữa các lần khởi động.
- `sequence` đều bằng 1 do mỗi phiên khởi động hiện chỉ phát một gói dữ liệu.
- `fs = 100 Hz` và `sample_count = 400`.
- `uptime_ms` được ghi nhận tại thời điểm xuất dữ liệu.

## 4. Đánh giá

Kết quả cho thấy chương trình ESP32 đã bổ sung và xuất được các trường metadata theo cấu trúc JSON Schema đã thống nhất ở D8. Dữ liệu vẫn duy trì hai kênh RED và IR, phục vụ cho bước xử lý tín hiệu và truyền dữ liệu ở các thành phần tiếp theo của hệ thống.

Lưu ý: Chương trình hiện phát một gói dữ liệu trong mỗi lần khởi động. Nếu chuyển sang phát nhiều gói trong cùng một phiên, cần tăng `sequence` sau mỗi lần gửi.
