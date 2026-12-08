# TV3 Technical Verification Report (Days 5–21 Local Integration)

> **Lưu ý minh bạch:** Toàn bộ số liệu dưới đây là **kết quả đo thực tế trên môi trường local** (`Mosquitto 127.0.0.1:1883`, `SQLite`, dữ liệu giả lập theo schema TV2 và thuật toán thật của TV1 `signal_processing/ppg_algorithm.py`). Kịch bản D13/D14 do TV3 đề xuất (`PROPOSED`), **chờ TV5 xác nhận chính thức**. Chưa bao gồm chạy thử với SQL Server máy thật của TV4 và Wokwi MQTT của TV2.

---

## 1. Đồng bộ hợp đồng tích hợp với TV4 (`origin/bao-dz`)

Đã đối chiếu [TV4_TRA_LOI_XAC_NHAN_TICH_HOP.md](../../TV4_TRA_LOI_XAC_NHAN_TICH_HOP.md) và cập nhật TV3 khớp 100%:
- Cột DB trong `SQLiteRepository` và `MSSQLRepository`: `device_id`, `boot_id`, `sequence`, `uptime_ms`, `sim_case`, `measured_at`, `received_at`, `heart_rate_bpm`, `spo2_percent`, `signal_quality`, `measurement_valid`, `error_code`, ràng buộc `UNIQUE (device_id, boot_id, sequence)`.
- Quy ước dữ liệu không hợp lệ (`is_valid=False`): chuyển sentinel `0.0` từ TV1 thành `NULL` (`None`) trước khi ghi DB.
- Quy ước `signal_quality`: `0 -> "good"`, `1 -> "no_signal"`, `2 -> "poor"`, khác -> `"unknown"`.
- Chu kỳ & ngưỡng trạng thái node: chu kỳ `4s`; `online <= 10s`, `stale <= 30s`, `offline > 30s`.
- API endpoints (`app/api.py`): `GET /health`, `GET /api/v1/measurements/latest`, `GET /api/v1/measurements` (`from`, `to`, `limit`, `valid_only`, trả `{"device_id", "count", "items"}` tăng dần), `GET /api/v1/devices/status` (trả `{"items": [...]}` kèm `last_boot_id`, `last_sequence`).

---

## 2. Kết quả kiểm thử tự động (`pytest tests/ -v`)

- **Tổng số test:** `44/44 PASSED` (`4.30s`).
- Bao phủ: schema TV2 (`RawSignalPayload`), validator + `rejected.jsonl` + `DEVICE_MISMATCH`, `LRUCache` + `SequenceTracker` `(device_id, boot_id, sequence)`, `tv1_adapter` (giữ nguyên `signal_processing/ppg_algorithm.py`), `SQLiteRepository` + `JsonlSpool.replay`, `summarize_log`, `mqtt_subscriber` (queue + worker), và các endpoint FastAPI.

---

## 3. Kết quả kiểm thử D13 & D14 (`scripts/run_d13_d14_verification.py` — `PROPOSED`)

### Kịch bản D13 (Duplicate, Reboot, Gap, DB Outage Spool/Replay)
- Tổng số gói publish qua Mosquitto (`127.0.0.1:1883`, `QoS=0`): `22` (Boot 1: 10 bản tin + 3 trùng + mô phỏng lỗi DB ở `seq=6,7`; Boot 2: 9 bản tin với `seq=5` bị drop).
- Kết quả thực tế:
  - `accepted_unique = 19` (khớp 10 + 9)
  - `duplicate = 3` (chặn trùng 100%)
  - `boot_resets = 1` (nhận diện đổi `boot_id` reset `sequence=1`)
  - `total_gaps = 1` (phát hiện thiếu `seq=5` ở Boot 2)
  - `spool_pending_after_recovery = 0` (2 bản tin lỗi DB được spool và replay thành công khi DB phục hồi)
  - `db_rows = 19`

### Kịch bản D14 (Batch 120 lượt gửi mô phỏng drop & duplicate)
- Số lượt dự kiến (`N_sent`): `120` (mô phỏng mất `3` gói, chèn trùng `16` gói -> `133` gói publish).
- Kết quả thực tế đo từ `logs/recv_log.csv` qua `summarize_log.py`:
  - `accepted_unique = 117`
  - `duplicate = 16` (`12.03%`)
  - `total_gaps = 3` (`gap_events = 3`)
  - `estimated_sent_by_sequence = 120`
  - `pdr_percent = 97.5%`
  - `tv1_valid = 93`, `tv1_invalid = 24` (`error_code=1`)
  - FastAPI kiểm tra sau batch: `api_history_count = 117`, `device status = online`, `last_boot_id = D14B0001`, `last_sequence = 120`.

---

## 4. Hạng mục còn chờ phối hợp thực địa với nhóm

1. **TV2:** Hoàn thiện firmware Wokwi publish JSON 10 trường lên `broker.hivemq.com:1883` (`nhom_iot_2026/health/esp32_tv2/measurement`, `QoS=0`) để chạy bài đo D14 & end-to-end D21 bằng dữ liệu từ Wokwi thật.
2. **TV4:** Chạy SQL scripts (`01_create_schema.sql`, `05_create_app_users.sql`) trên SQL Server máy TV4 và gửi `SQL_SERVER` + thông tin đăng nhập `hrspo2_writer` riêng cho TV3 điền vào `.env` (`DATABASE_BACKEND=mssql`).
3. **TV5:** Xác nhận bộ test D13/D14/D21 và thực hiện chạy kiểm thử tích hợp end-to-end thực tế.


---

## 5. Kết quả kiểm thử Days 22–26 (bổ sung sau đồng bộ D15–D30)

- **`pytest -v` (toàn bộ `tests/` theo `pytest.ini`):** **46/46 PASSED** (`2.97s`), bao gồm thêm `tests/test_replay_bidmc.py` cho Days 22–25.
- **Day 26 Soak & Fault-Injection (`python -m scripts.run_d26_soak_and_fault_test --count 200`):**
  - Phase 1: `received_total = 124`, `accepted_unique = 100`, `duplicate = 21`, `rejected = 3` (kèm giả lập mất kết nối DB từ `seq=90..95` → đệm vào `spool.jsonl` và replay sạch khi DB phục hồi).
  - Phase 2 (dừng và khởi động lại subscriber): `SequenceTracker` tự nạp lại khóa đã lưu từ DB (`seed_known`), bắt đúng cả `3/3` bản tin trùng gửi lại xuyên lần restart (`accepted_unique = 100`, `duplicate = 3`), nhận đúng retained status `"online"` → `"offline"`.
  - Tổng hợp cuối: `db_rows_persisted = 200`, `accepted_unique = 200`, `duplicate = 24`, `rejected = 3`, `pdr_percent = 100.0%`, `spool_pending_final = 0`, `tv1_valid = 160`, `tv1_invalid = 40`.
