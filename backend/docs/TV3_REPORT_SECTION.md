# Phần Báo Cáo Kỹ Thuật — TV3 (Truyền thông MQTT & Backend) — Day 27

> Tài liệu này tổng hợp thiết kế và bằng chứng kiểm thử thực tế của **module TV3** phục vụ ghép vào Chương 3 và Chương 4 của báo cáo NCKH.

---

## 1. Kiến trúc luồng truyền và xử lý dữ liệu (TV2 → TV3 → TV1 → TV4)

1. **Giao thức truyền (MQTT vs HTTP):** Nhóm chọn **MQTT** (`paho-mqtt 2.2.0`) qua broker `broker.hivemq.com:1883` (`QoS 0`, khớp giới hạn thư viện `PubSubClient` trên ESP32) để giảm overhead header khi gửi gói PPG 400 mẫu (~6–8 KB JSON mỗi 4 giây), hỗ trợ wildcard topic và cơ chế LWT/retained cho trạng thái thiết bị.
2. **Kênh nhận & Trạng thái kết nối:**
   - Measurement topic: `nhom_iot_2026/health/+/measurement`
   - Status/LWT topic: `nhom_iot_2026/health/+/status` (`online` / LWT `offline`, `retained = true`, `QoS 0`)
   - Cơ chế reconnect exponential backoff (`1s → 30s`) kết hợp logging `on_connect` / `on_disconnect` giúp nhận diện nhanh lỗi mạng hoặc xung đột `client_id`.
3. **Tách luồng bất đồng bộ (`queue.Queue` + Worker Thread):**
   - Callback `on_message` chỉ đưa bản tin vào hàng đợi giới hạn (`maxsize = 5000`), không chạy DSP hay ghi DB trực tiếp trên network thread của Paho để tránh nghẽn keepalive.
4. **Kiểm tra hợp lệ (`app/validator.py`) & Chống trùng (`app/dedupe.py`):**
   - Giải mã UTF-8 an toàn, parse JSON, kiểm tra chặt 10 trường theo Schema v1.0 (`RawSignalPayload` với `StrictInt`, `len(red) == len(ir) == sample_count`, `extra="forbid"`) và đối chiếu `device_id` giữa topic và payload (`DEVICE_MISMATCH`). Bản tin sai được ghi vào `logs/rejected.jsonl` không làm dừng dịch vụ.
   - Khóa chống trùng kết hợp 3 thành phần **`(device_id, boot_id, sequence)`** (đồng bộ từ tầng `SequenceTracker` đến `UNIQUE` trong DB) giải quyết trường hợp ESP32 khởi động lại làm `sequence` reset mà không bỏ nhầm gói mới, đồng thời vẫn phát hiện được `gap` và `out_of_order`.
5. **Tích hợp xử lý TV1 & Lưu trữ bền vững cho TV4:**
   - Adapter `app/tv1_adapter.py` gọi trực tiếp `process_ppg` + `validate_output` của TV1, chuyển sentinel `0.0` khi `is_valid = false` thành `NULL` theo ràng buộc `CHECK` của `HRSpO2Db`, và suy ra `signal_quality` từ `error_code` (`0 -> good`, `1 -> no_signal`, `2 -> poor`).
   - Ghi idempotent vào SQLite (test độc lập) hoặc SQL Server (`MSSQLRepository`), tự đệm ra `logs/spool.jsonl` khi mất kết nối DB và tự replay khi DB phục hồi.

---

## 2. Kết quả kiểm thử kỹ thuật đã đo trên TV3 (Môi trường Local)

> **Phạm vi dữ liệu đo:** Số liệu dưới đây đo trên **Mosquitto local (`127.0.0.1:1883`) + SQLite + dữ liệu PPG mô phỏng theo schema TV2 + thuật toán thật của TV1**.

- **Kiểm thử tự động đơn vị & tích hợp (`pytest`):** xem kết quả thực chạy mới nhất trong [TV3_D21_TEST_REPORT.md](TV3_D21_TEST_REPORT.md).
- **Kiểm thử độ bền & chèn lỗi (Day 26 — `scripts/run_d26_soak_and_fault_test.py`):** kiểm tra luồng liên tục, dừng/khởi động lại subscriber giữa chừng, giả lập mất kết nối DB + phục hồi qua spool, và burst bản tin lỗi.

---

## 3. Giới hạn đã ghi nhận (để nêu trung thực trong báo cáo)

1. **Latency một chiều:** Vì ESP32/Wokwi hiện gửi `uptime_ms` chưa đồng bộ NTP với máy chủ backend, TV3 tạm gán `measured_at = received_at` (UTC server) và **không** công bố giá trị độ trễ truyền một chiều tuyệt đối.
2. **SpO₂ mô phỏng:** Giá trị SpO₂ được tính từ tín hiệu RED/IR mô phỏng bằng công thức xấp xỉ chưa hiệu chuẩn trên cảm biến quang học thật, chỉ minh họa pipeline end-to-end.
3. **Chất lượng tín hiệu (`signal_quality`):** Được suy ra từ `error_code` của TV1 (`0/1/2`), chưa phải chỉ số SQI độc lập.
4. **Broker công cộng (`broker.hivemq.com`):** Chỉ dùng cho mô phỏng học thuật với dữ liệu giả lập, không truyền dữ liệu cá nhân/y tế nhạy cảm.
