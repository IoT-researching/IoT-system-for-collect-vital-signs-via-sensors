# Runbook Demo & Bàn Giao — Module TV3 (Days 29–30)

## 1. Thứ tự khởi động chuẩn khi Demo (Day 29)

1. **Kiểm tra Database (nếu dùng SQL Server):**
   - Đảm bảo service `SQL Server` đang chạy; đã chạy `01_create_schema.sql` → `03_reference_tables.sql` → `02_views_and_queries.sql`.
   - Kiểm tra `.env` đúng `DATABASE_BACKEND=mssql` (hoặc `sqlite` nếu demo độc lập 1 máy) và `MQTT_BROKER_HOST=broker.hivemq.com`.
2. **Khởi động TV3 MQTT Subscriber (Terminal 1):**
   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   python -m app.mqtt_subscriber
   ```
   Xác nhận log hiện: `Connected to MQTT Broker successfully!` và subscribed đủ 2 topic `.../measurement` và `.../status`.
3. **Khởi động TV3 FastAPI (Terminal 2 — để TV4 kiểm tra `/health` hoặc gọi API):**
   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   uvicorn app.api:app --host 0.0.0.0 --port 8000
   ```
   Kiểm tra `http://127.0.0.1:8000/health` trả `{"status":"ok","db":"ok",...}`.
4. **Khởi động Wokwi ESP32 (TV2)** và **Streamlit Dashboard (TV4)**.

---

## 2. Phương án B (khi Wokwi / mạng Internet / HiveMQ gặp sự cố)

1. Đổi `MQTT_BROKER_HOST=127.0.0.1` trong `.env` và chạy `mosquitto -v -p 1883` tại máy local.
2. Chạy `python -m app.mqtt_subscriber` như bình thường.
3. Replay dữ liệu mẫu (`samples/mock_messages.jsonl` hoặc `scripts/fake_publisher.py`) lên `127.0.0.1:1883` topic `nhom_iot_2026/health/esp32_tv2/measurement` để chứng minh toàn bộ luồng `MQTT → TV1 → DB → API/Dashboard` vẫn hoạt động thông suốt.

---

## 3. Bộ 10 câu hỏi phản biện & trả lời mẫu cho TV3

1. **Vì sao chọn MQTT thay vì HTTP?** MQTT nhẹ header hơn HTTP POST khi gửi liên tục mỗi 4 giây (~6–8 KB PPG), hỗ trợ pub/sub tách rời publisher/subscriber, và có sẵn LWT + retained message cho trạng thái thiết bị.
2. **Vì sao dùng QoS 0?** Thư viện `PubSubClient` trên ESP32 hỗ trợ publish QoS 0 ổn định cho payload lớn; vì vậy mất gói có thể xảy ra khi rớt mạng và nhóm đo trung thực bằng PDR qua `sequence`.
3. **Làm sao phát hiện bản tin trùng khi ESP32 reboot reset `sequence`?** TV3 dùng khóa ghép 3 trường **`(device_id, boot_id, sequence)`** ở cả RAM (`SequenceTracker`) lẫn ràng buộc `UNIQUE` trong SQL Server/SQLite. Khi `boot_id` đổi, `sequence` bắt đầu lại không bị nhận nhầm là trùng.
4. **Nếu DB bị tắt giữa chừng thì sao?** Worker thread bắt lỗi ghi DB, lưu bản tin sang `logs/spool.jsonl`, và tự động `replay()` idempotent ngay khi DB hoạt động lại.
5. **Làm sao bảo vệ callback mạng của Paho không bị treo?** `on_message` chỉ đẩy message vào `queue.Queue(maxsize=5000)`, việc xử lý DSP (TV1) và ghi DB chạy ở worker thread riêng.
6. **Bản tin JSON lỗi từ thiết bị có làm sập backend không?** Không; `validator.py` bắt riêng `UnicodeDecodeError`, `JSONDecodeError`, `ValidationError` và ghi ra `logs/rejected.jsonl`.
7. **Vì sao bản tin `is_valid = false` (No Finger) vẫn lưu vào DB?** Để dashboard phân biệt thiết bị đang gửi nhưng chưa đặt tay (`invalid`) với thiết bị mất kết nối (`offline`), nhưng `heart_rate_bpm` và `spo2_percent` bắt buộc lưu `NULL` (cấm lưu `0`).
8. **Vì sao không tính latency một chiều?** ESP32 hiện gửi `uptime_ms` và chưa đồng bộ NTP với máy chủ, nên trừ 2 đồng hồ sẽ sai lệch.
9. **Làm sao phân biệt `online`, `stale`, `offline`?** Dựa theo tuổi bản tin cuối (`received_at` UTC server) với chu kỳ gửi 4s: `<= 10s` là `online`, `<= 30s` là `stale`, `> 30s` là `offline`; kết hợp topic LWT `/status`.
10. **Làm sao chuyển từ SQLite demo sang SQL Server?** Chỉ đổi `DATABASE_BACKEND=mssql` và `MSSQL_CONNECTION_STRING` trong `.env`, không cần sửa code pipeline nhờ `MeasurementRepository`.

---

## 4. Checklist bàn giao Day 30

- [ ] Toàn bộ `pytest` pass (`pytest -v`)
- [ ] Không chứa `.env`, mật khẩu thật, file `.db`, log tạm trong gói bàn giao / repo Git
- [ ] Đã có `.env.example`, `requirements.txt`, `README.md`, `docs/api_contract.md`, `docs/json_schema_v1.json`
- [ ] Đã kiểm thử lại bằng bản cài mới theo `README.md`
