# TV2 – D8: JSON Schema chính thức cho dữ liệu RED/IR

## 1. Mục đích

Chuẩn hóa cấu trúc dữ liệu RED/IR do ESP32 tạo ra để truyền đến Backend thông qua MQTT.

Dữ liệu được thiết kế để Backend tiếp nhận và chuyển cho thuật toán PPG xử lý HR và SpO2.

## 2. Phương thức truyền

- Thiết bị gửi: ESP32 mô phỏng trên Wokwi.
- Gateway: Wokwi Public Gateway.
- Giao thức: MQTT.
- Broker: Cloud MQTT Broker.
- Dữ liệu truyền: JSON chứa hai kênh RED và IR.

## 3. Cấu trúc JSON đề xuất

| Trường | Kiểu dữ liệu | Mô tả |
|---|---|---|
| schema_version | string | Phiên bản schema |
| device_id | string | Định danh thiết bị ESP32 |
| boot_id | string | Định danh phiên khởi động |
| sequence | integer | Số thứ tự gói tin trong phiên |
| uptime_ms | integer | Thời gian hoạt động tính từ lúc khởi động (ms) |
| case | string | Tên kịch bản mô phỏng, chỉ dùng kiểm thử |
| fs | integer | Tần số lấy mẫu (Hz) |
| sample_count | integer | Số mẫu của mỗi kênh |
| red | array of integer | Dữ liệu RED |
| ir | array of integer | Dữ liệu IR |

## 4. Ví dụ gói JSON

{
  "schema_version": "1.0",
  "device_id": "esp32_tv2",
  "boot_id": "a1b2c3d4",
  "sequence": 1,
  "uptime_ms": 4000,
  "case": "Clean 75 bpm",
  "fs": 100,
  "sample_count": 400,
  "red": [95000, 95100, 95200],
  "ir": [100000, 100100, 100200]
}

Lưu ý: Mảng trong ví dụ chỉ minh họa cấu trúc, không phải gói dữ liệu hoàn chỉnh. Khi truyền thực tế, mỗi mảng có 400 phần tử.

## 5. Quy tắc sequence và boot_id

- device_id giữ cố định cho một thiết bị.
- boot_id được tạo mới mỗi lần ESP32 khởi động.
- sequence bắt đầu từ 0 trong mỗi phiên và tăng 1 sau mỗi gói.
- Khi ESP32 reboot, sequence được phép quay lại 0 vì boot_id đã thay đổi.
- Backend sử dụng bộ ba (device_id, boot_id, sequence) để nhận diện bản tin trùng.

## 6. Quy tắc dữ liệu

- fs phải lớn hơn 0; cấu hình mô phỏng hiện tại là 100 Hz.
- sample_count phải bằng số phần tử của cả red và ir.
- red và ir phải có cùng độ dài.
- Dữ liệu RED/IR phải là số nguyên không âm.
- Với cấu hình hiện tại, sample_count = 400.
- case là trường phục vụ kiểm thử, có thể không xuất hiện trong phiên bản triển khai thực tế.

## 7. Giới hạn

Đây là schema cho dữ liệu mô phỏng RED/IR. Chưa bao gồm kết quả HR/SpO2 vì các giá trị này được tính bởi thuật toán PPG ở bước xử lý tiếp theo.

Các thông tin MQTT như broker address, port, topic và thông tin xác thực sẽ được bổ sung sau khi nhóm thống nhất cấu hình kết nối.