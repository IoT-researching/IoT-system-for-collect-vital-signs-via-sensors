# TV3 Progress Log — Day 4

## Chủ đề: Mock Data & Fake Publisher

### 1. Mục tiêu

Xây dựng công cụ tạo dữ liệu mô phỏng theo schema thống nhất với TV2, giúp TV3 có thể phát triển và kiểm thử backend độc lập với ESP32 thật và MQTT.

### 2. Công việc đã thực hiện

- Xây dựng Fake Publisher bằng Python.
- Tạo sample JSON `clean_75.json`.
- Mô phỏng tín hiệu RED và IR.
- Cấu hình sampling frequency `fs = 100 Hz`.
- Cấu hình mỗi cửa sổ tín hiệu có `sample_count = 400`, tương đương 4 giây dữ liệu.
- Sinh payload JSON theo schema TV2.
- Xuất dữ liệu dạng JSONL vào `samples/mock_messages.jsonl`.
- Xây dựng script `verify_mock_data.py` để kiểm tra cấu trúc và tính hợp lệ của dữ liệu.
- Hỗ trợ mô phỏng duplicate message và dropped message.
- Hỗ trợ chạy batch test với số lượng message tùy chỉnh.

### 3. Schema dữ liệu mô phỏng

Các trường chính:

- `schema_version`
- `device_id`
- `boot_id`
- `sequence`
- `uptime_ms`
- `case`
- `fs`
- `sample_count`
- `red`
- `ir`

Mỗi message gồm 400 mẫu RED và 400 mẫu IR.

### 4. Kết quả kiểm thử

| Test case | Cấu hình | Kết quả |
|---|---|---|
| Basic test | 1 message | 1/1 PASS |
| Duplicate test | 20 lượt, duplicate rate 30% | 20 message được tạo, 5 duplicate, 20/20 PASS |
| Drop test | 20 lượt, drop rate 20% | 15 message được tạo, 5 drop, 15/15 PASS |
| Batch test | 100 lượt, duplicate 10%, drop 5% | 96 message được tạo, 12 duplicate, 4 drop, 96/96 PASS |

### 5. Kết quả verification cuối cùng

```text
===== VERIFICATION SUMMARY =====
Total : 96
Passed: 96
Failed: 0
RESULT: ALL MESSAGES VALID
```

**Kết luận:** Toàn bộ 96 message được sinh ra trong batch test cuối đều vượt qua các điều kiện kiểm tra cấu trúc dữ liệu của verifier. Fake Publisher hoạt động và hỗ trợ mô phỏng message, duplicate và drop để phục vụ phát triển backend.

### 6. Hạn chế

- Tín hiệu RED/IR hiện tại là dữ liệu mô phỏng, chưa phải tín hiệu PPG thực tế.
- Duplicate và drop đang được mô phỏng ở tầng Fake Publisher, chưa phải mất gói trên mạng MQTT thực tế.
- Chưa thực hiện deduplication ở backend.
- Chưa kết nối ESP32/Wokwi với MQTT broker thật.

### 7. Công việc tiếp theo

Chuyển sang Day 5: xây dựng MQTT Subscriber v0, nhận message, decode payload JSON, log dữ liệu và xử lý message lỗi mà không làm chương trình crash.


---

# TV3 Progress Log — Days 5–12

## 1. Tóm tắt công việc đã hoàn thành (phần độc lập của TV3)

### Day 5 — MQTT Subscriber v0 & Debug reconnect loop
- Chẩn đoán nguyên nhân lặp log kết nối mỗi ~2 giây: trùng `client_id` cố định khi có nhiều client kết nối đồng thời vào Mosquitto broker và thiếu callback `on_disconnect`.
- Bổ sung `on_disconnect` (theo chuẩn `paho-mqtt` 2.2.0 `CallbackAPIVersion.VERSION2`), cấu hình `reconnect_delay_set(min_delay=1, max_delay=30)`, log thêm `Client ID`.

### Days 6–9 — Quy tắc validate, Schema v1.0, Parser & `rejected.jsonl`
- Tạo tài liệu `docs/validate_rules_v0.1.md` và `docs/json_schema_v1.json` theo đúng **AGREED TV2 → TV3 JSON Schema** (`schema_version`, `device_id`, `boot_id`, `sequence`, `uptime_ms`, `case`, `fs`, `sample_count`, `red`, `ir`).
- Cập nhật `app/schemas.py` (`RawSignalPayload`, `TV1ProcessingResult`, `ValidationStatus`, `ReasonCode`, `ValidationResult`).
- Cập nhật `app/validator.py`: decode UTF-8 an toàn, parse JSON, kiểm tra `sample_count == len(red) == len(ir)`, từ chối `bool` ở các trường số nguyên, kiểm tra `device_id` theo topic, chuẩn hóa `received_at` UTC, và ghi bản tin lỗi vào `logs/rejected.jsonl` qua `RejectedMessageLogger`.
- Tạo bộ mẫu lỗi `samples/invalid_samples.jsonl` (10 ca lỗi).

### Days 10–12 — Config TLS, Topic spec, Deduplication & Sequence Tracking
- Cập nhật `app/config.py` và `.env.example` hỗ trợ đọc biến `.env` (`MQTT_BROKER_HOST`/`MQTT_HOST`, `MQTT_TOPIC`/`MQTT_TOPIC_MEASUREMENT`, `MQTT_TLS_ENABLED`, `MQTT_CA_CERTS`, `MQTT_RECONNECT_MIN_DELAY`, `MQTT_RECONNECT_MAX_DELAY`, `REJECTED_LOG_PATH`, `RECV_LOG_PATH`).
- Tạo `docs/topic_spec.md` mô tả quy tắc tách và đối chiếu `device_id` từ topic (`DEVICE_MISMATCH`).
- Cập nhật `app/dedupe.py`: triển khai `SequenceTracker` và `LRUCache` theo khóa chống trùng đã thống nhất `(device_id, boot_id, sequence)`, phát hiện trùng, `new_boot`, `gap`, và `out_of_order`.
- Tích hợp toàn bộ pipeline vào `app/mqtt_subscriber.py` và ghi log nhận chi tiết vào `logs/recv_log.csv`.

## 2. Kết quả kiểm thử sau chỉnh sửa

- `py_compile` các module (`config.py`, `schemas.py`, `validator.py`, `dedupe.py`, `mqtt_subscriber.py`): **PASS**.
- `pytest tests/ -v`: **35/35 PASSED** (`test_validator.py`, `test_dedupe.py`, `test_mqtt_subscriber.py`).
- Replay end-to-end qua Mosquitto cục bộ (`127.0.0.1:1883`) với `samples/mock_messages.jsonl` (96 bản tin) + `samples/invalid_samples.jsonl` (10 bản tin):
  - `received_total = 106`
  - `accepted_unique = 84`
  - `duplicate = 12`
  - `rejected = 10`
  - `recv_log.csv` ghi đủ 106 dòng; `rejected.jsonl` ghi đủ 10 dòng.

## 3. Các mục đang chờ xác nhận tích hợp từ nhóm (`NEEDS CONFIRMATION`)

- **Với TV2 & Nhóm (MQTT thực tế & kiểm thử Wokwi Days 10–12):**
  - Broker chính thức cho Wokwi, port, TLS, username/password, topic cuối cùng, QoS (`0` hay `1`), chiến lược `client_id` và chính sách reconnect.
  - Firmware TV2 hiện trong thư mục `firmware/wokwi_esp32/sketch.ino` mới in Serial `{case, fs, red, ir}`, chưa publish MQTT đủ 10 trường theo schema đã thống nhất → chưa thực hiện bước nhận payload thật từ Wokwi.
- **Với TV1 (chuẩn bị tích hợp tuần 3):**
  - Interface gọi hàm/package của TV1 (hoặc xác nhận dùng **MOCK** tạm thời để nối pipeline).
- **Với TV4 (chuẩn bị tích hợp tuần 3):**
  - Thiết kế bảng SQL Server/SQLite chính thức và API contract (`api.py`, `sqlite_repo.py`, `mssql_repo.py` hiện vẫn đang giữ scaffold cũ).


---

# TV3 Progress Log — Tích hợp TV1, cấu hình TV2 & Backend Days 13–20 (bản tạm chờ chốt thêm từ TV4/TV5)

## 1. Cập nhật từ repo GitHub & Google Drive của nhóm

- **TV1 (`origin/mem/linh`):** Đã đưa nguyên bản `signal_processing/ppg_algorithm.py` vào dự án và tạo adapter `app/tv1_adapter.py` gọi `process_ppg` + `validate_output`, ánh xạ `hr=0.0/spo2=0.0` khi `is_valid=False` thành `None` (`NULL` trong DB).
- **TV2 (đã xác nhận cấu hình MQTT D10–D12):** Cập nhật `.env`, `.env.example`, `app/config.py`, `docs/topic_spec.md` sang `broker.hivemq.com:1883`, không TLS, không auth, `QoS=0`, topic `nhom_iot_2026/health/+/measurement`.
- **TV4 (`origin/bao-dz`):** Đã đối chiếu schema `HRSpO2Db` (`sql/01_create_schema.sql`, `hrdash/db.py`) để cập nhật `SQLiteRepository` và `MSSQLRepository` (`devices`, `measurements`, `NULL` khi invalid, xử lý trùng idempotent), đồng thời tách các endpoint FastAPI (`app/api.py`) gồm `/health`, `/api/v1/measurements`, `/api/v1/measurements/latest`, `/api/v1/devices`, `/api/v1/devices/{id}/latest`, `/api/v1/devices/status`.

## 2. Hoàn thiện luồng xử lý TV3 (Days 13–20 độc lập)

- **Kiến trúc bất đồng bộ (`app/mqtt_subscriber.py`):** Dùng `queue.Queue` + worker thread tách khỏi vòng lặp mạng Paho (`on_message` → queue → `validate_payload` → `SequenceTracker` → `tv1_adapter` → `repo.save` + `JsonlSpool` → `logs/recv_log.csv`).
- **Spool phục hồi (`app/spool.py`):** Hỗ trợ đệm JSONL khi DB lỗi và `replay(repo)` tự động ghi bù khi DB phục hồi.
- **Thống kê D14 (`scripts/summarize_log.py`):** Đọc `logs/recv_log.csv` tính `accepted_unique`, `duplicate`, `rejected`, `total_gaps`, `estimated_sent_by_sequence`, `PDR (%)`, `duplicate_rate (%)`, `tv1_valid`/`tv1_invalid`, kèm ghi chú chưa có NTP nên không kết luận latency một chiều.

## 3. Các điểm sai khác cần xác nhận thêm với TV4 & TV5 (`NEEDS CONFIRMATION`)

1. **Với TV4 (cấu trúc `dbo.measurements`):**
   - Bảng `sql/01_create_schema.sql` của TV4 hiện dùng `UNIQUE (device_id, sequence)` (chưa có cột `boot_id`), trong khi TV2 & TV3 thống nhất khóa chống trùng `(device_id, boot_id, sequence)`.
   - Cột `measured_at` của TV4 yêu cầu `DATETIME2(3) NOT NULL` từ đồng hồ thiết bị, còn TV2 hiện chỉ gửi `uptime_ms` (chưa có NTP); TV3 đang tạm gán `received_at` (server UTC) cho `measured_at`.
   - Cột `signal_quality` của TV4 là `NOT NULL`, còn TV1 không trả `signal_quality`; TV3 đang tạm map `error_code`: `0 -> "good"`, `1 -> "no_signal"`, `2 -> "poor"`.
   - Chốt xem TV4 chỉ đọc thẳng SQL Server hay có dùng thêm FastAPI của TV3 không.
2. **Với TV2 & TV5:**
   - Chờ TV2 hoàn thiện publish JSON 10 trường từ Wokwi lên `broker.hivemq.com` để chạy thử nghiệm 100–200 bản tin (D14) và kiểm thử toàn luồng end-to-end (D21) cùng TV5.


---

# TV3 Progress Log — Đồng bộ TV4 & Kiểm thử D13–D21 (Local)

- Đã đọc và đồng bộ 100% theo `origin/bao-dz` (`TV4_TRA_LOI_XAC_NHAN_TICH_HOP.md` & `Dashboard/sql/01_create_schema.sql`):
  - Cập nhật `SQLiteRepository`, `MSSQLRepository`, và `app/api.py` dùng đúng tên cột `sim_case`, `boot_id`, `uptime_ms`, khóa `UNIQUE (device_id, boot_id, sequence)`, ngưỡng `online <= 10s / stale <= 30s / offline > 30s`, và định dạng JSON trả về cho `/health`, `/api/v1/measurements/latest`, `/api/v1/measurements`, `/api/v1/devices/status`.
- Giữ nguyên code TV1 (`signal_processing/ppg_algorithm.py`).
- Tạo `scripts/run_d13_d14_verification.py` (`PROPOSED`, chờ TV5 xác nhận) và ghi kết quả đo thực tế tại `docs/TV3_D21_TEST_REPORT.md`:
  - `pytest tests/ -v`: **44/44 PASSED**.
  - D13 resilience test: `19/19` unique lưu DB, `3/3` duplicate bị chặn, `1` reboot, `1` gap, `2` bản tin spooled được replay sạch.
  - D14 batch test (`120` attempts): `accepted_unique=117`, `duplicate=16`, `total_gaps=3`, `PDR=97.5%`, `tv1_valid=93`, `tv1_invalid=24`.

- **Bổ sung TV2 D13 Status / LWT:**
  - Cập nhật `app/config.py`, `.env`, `.env.example`, `docs/topic_spec.md` thêm `MQTT_TOPIC_STATUS=nhom_iot_2026/health/+/status` (`QoS=0`, `retained=true`).
  - Cập nhật `app/mqtt_subscriber.py` subscribe song song cả measurement và status topic, xử lý retained/live `"online"` và `"offline"`, cập nhật vào `SQLiteRepository` (`devices.lwt_status`, `devices.lwt_updated_at`).
  - `pytest tests/ -q`: **45 passed**.


---

# TV3 Progress Log — Hoàn thiện Days 15–30 (Phần độc lập của TV3)

- **Days 22–25 (`scripts/replay_bidmc.py`, `tests/test_replay_bidmc.py`):** Hỗ trợ đọc CSV nguồn BIDMC/tổng hợp, chạy cửa sổ 4 giây qua TV1 (`ppg_algorithm.py`), xuất `hr_estimates CSV` (`t_sec, hr_est_bpm, is_valid`) chuẩn TV4 (`import_bidmc.py`) với ô trống (`NULL`) khi invalid.
- **Day 26 (`scripts/run_d26_soak_and_fault_test.py`):** Kiểm thử luồng 200 bản tin liên tục + lỗi mạng/DB + khởi động lại subscriber + retained LWT; bổ sung `SequenceTracker.seed_known()` nạp khóa đã lưu từ DB khi khởi động lại để tránh đếm lặp `recv_log.csv` xuyên restart.
- **Days 27–30 (Tài liệu & Bàn giao):**
  - Cập nhật `README.md` hoàn chỉnh (cài đặt, `.env` cho HiveMQ/SQLite/SQL Server, chạy Subscriber & FastAPI, các lệnh test).
  - Tạo `docs/api_contract.md`, `docs/TV3_REPORT_SECTION.md`, `docs/TV3_RUNBOOK_DEMO_D29_D30.md`.
  - Thêm `pytest.ini` (`testpaths = tests`) và cập nhật `scripts/diagnose_validator.py`, `scripts/test_validator_manual.py`.
- **Kiểm thử sau chỉnh sửa cuối:** `pytest -q` **46/46 PASSED**, Day 26 200-message soak/fault suite **PASS (`200/200` DB rows, `0` spool pending)**.
