# IoT Health Backend — Module TV3 (IoT / Backend)

Module **TV3** trong đề tài NCKH *"Hệ thống IoT thu thập tín hiệu sự sống (HR & SpO₂) phục vụ cứu hộ và tình huống khẩn cấp"*:
nhận tín hiệu PPG thô (`red`, `ir`) từ ESP32/Wokwi (TV2) qua MQTT, kiểm tra hợp lệ theo schema v1.0, chống trùng theo `(device_id, boot_id, sequence)`, gọi thuật toán TV1 (`signal_processing/ppg_algorithm.py`), lưu SQLite / SQL Server (`HRSpO2Db` của TV4), ghi log phục vụ đánh giá truyền thông, và cung cấp REST API (FastAPI).

> ⚠️ **Lưu ý phạm vi nghiên cứu:** Dữ liệu đầu vào từ Wokwi là tín hiệu mô phỏng; SpO₂ dùng công thức xấp xỉ chưa hiệu chuẩn y tế. Các ngưỡng cảnh báo và độ tin cậy chỉ phục vụ minh họa/nghiên cứu, **không dùng cho chẩn đoán lâm sàng**.

---

## 1. Cấu trúc thư mục chính

```text
backend/
├── app/
│   ├── config.py                 # Đọc cấu hình từ .env
│   ├── schemas.py                # RawSignalPayload (TV2 10 trường), TV1ProcessingResult, ProcessedMeasurement
│   ├── validator.py              # Giải mã UTF-8, parse JSON, validate schema, đối chiếu topic, rejected.jsonl
│   ├── dedupe.py                 # SequenceTracker & LRUCache theo khóa (device_id, boot_id, sequence)
│   ├── tv1_adapter.py            # Adapter gọi TV1 ppg_algorithm.py & đổi sentinel 0.0 -> NULL khi invalid
│   ├── spool.py                  # JsonlSpool đệm khi DB lỗi và tự replay khi DB phục hồi
│   ├── mqtt_subscriber.py        # MQTT Subscriber (measurement + retained status/LWT) + queue worker thread
│   ├── api.py                    # FastAPI REST API (/health, /api/v1/measurements*, /api/v1/devices/status)
│   └── storage/
│       ├── base.py               # Interface MeasurementRepository + helper trạng thái 10s/30s
│       ├── sqlite_repo.py        # SQLite repository (test độc lập)
│       └── mssql_repo.py         # Microsoft SQL Server repository (pyodbc, khớp HRSpO2Db của TV4)
├── signal_processing/
│   └── ppg_algorithm.py          # Mã nguồn thuật toán của TV1 (giữ nguyên bản)
├── scripts/
│   ├── fake_publisher.py         # Sinh dữ liệu PPG giả lập JSONL (Day 4)
│   ├── verify_mock_data.py       # Kiểm tra cấu trúc dữ liệu giả lập
│   ├── summarize_log.py          # Tính PDR, duplicate rate, gap từ logs/recv_log.csv (Day 14)
│   ├── replay_bidmc.py           # Replay CSV BIDMC qua TV1 -> xuất hr_estimates CSV cho TV4 (Days 22–25)
│   ├── export_csv.py             # Xuất measurements từ SQLite ra CSV
│   ├── run_d13_d14_verification.py # Kiểm thử D13 & D14 qua Mosquitto cục bộ
│   └── run_d26_soak_and_fault_test.py # Kiểm thử độ bền & fault injection (Day 26)
├── samples/                      # clean_75.json, mock_messages.jsonl, invalid_samples.jsonl
├── tests/                        # Bộ pytest tự động
├── docs/                         # Tài liệu schema, validate rules, API contract, báo cáo, runbook
├── .env.example                  # Mẫu cấu hình (không chứa mật khẩu thật)
├── pytest.ini
└── requirements.txt
```

---

## 2. Yêu cầu môi trường & Cài đặt (Windows PowerShell)

- Python **3.11+** (đã kiểm thử trên `3.14.3`)
- Nếu chạy SQL Server (`DATABASE_BACKEND=mssql`): Microsoft SQL Server + **ODBC Driver 17** hoặc **18 for SQL Server**
- Nếu chạy test MQTT cục bộ: Mosquitto (`mosquitto -v -p 1883`)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

*(Nếu PowerShell chặn script kích hoạt venv: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`)*

---

## 3. Cấu hình `.env`

### Chế độ A — Kết nối Wokwi (TV2) & lưu SQLite cục bộ (mặc định trong `.env.example`)
- `MQTT_BROKER_HOST=broker.hivemq.com`
- `MQTT_BROKER_PORT=1883`
- `MQTT_TOPIC=nhom_iot_2026/health/+/measurement`
- `MQTT_TOPIC_STATUS=nhom_iot_2026/health/+/status`
- `MQTT_QOS=0`
- `DATABASE_BACKEND=sqlite`

### Chế độ B — Lưu vào Microsoft SQL Server (`HRSpO2Db` của TV4)
1. Chạy các script SQL trong nhánh của TV4 (`01_create_schema.sql`, `03_reference_tables.sql`, `02_views_and_queries.sql`, và `05_create_app_users.sql` nếu kết nối khác máy).
2. Sửa trong `.env`:
   - `DATABASE_BACKEND=mssql`
   - `MSSQL_CONNECTION_STRING=DRIVER={ODBC Driver 17 for SQL Server};SERVER=localhost\SQLEXPRESS;DATABASE=HRSpO2Db;Trusted_Connection=yes;TrustServerCertificate=yes;Connection Timeout=5;`
   *(Nếu nối sang máy TV4 qua SQL Authentication, thay `DRIVER={ODBC Driver 18 for SQL Server};SERVER=<IP_MAY_TV4>,1433;DATABASE=HRSpO2Db;UID=hrspo2_writer;PWD=<MAT_KHAU>;TrustServerCertificate=yes;Connection Timeout=5;`)*

### Chế độ C — Test cục bộ không cần Internet
Đặt `MQTT_BROKER_HOST=127.0.0.1` trong `.env` và bật Mosquitto local.

---

## 4. Chạy hệ thống

### Khởi động MQTT Subscriber (Terminal 1)
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m app.mqtt_subscriber
```
Log được ghi vào:
- `logs/recv_log.csv` (mọi bản tin nhận, trạng thái `ACCEPTED`/`DUPLICATE`/`REJECTED`, `gap`, `hr`, `spo2`, `is_valid`, `error_code`)
- `logs/rejected.jsonl` (chi tiết bản tin lỗi + payload cắt ngắn)
- `logs/spool.jsonl` (tự động đệm nếu DB lỗi và replay khi DB phục hồi)

### Khởi động FastAPI Server (Terminal 2)
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.api:app --host 0.0.0.0 --port 8000
```
Mở Swagger UI tại `http://127.0.0.1:8000/docs`. Xem chi tiết endpoint tại [docs/api_contract.md](docs/api_contract.md).

---

## 5. Kiểm thử & Công cụ

```powershell
# Chạy toàn bộ unit test
.\.venv\Scripts\python.exe -m pytest -v

# Thống kê PDR, duplicate rate, gap từ logs/recv_log.csv (Day 14)
.\.venv\Scripts\python.exe -m scripts.summarize_log --log logs/recv_log.csv

# Chạy kiểm thử D13 & D14 qua Mosquitto local (127.0.0.1:1883)
.\.venv\Scripts\python.exe -m scripts.run_d13_d14_verification --attempts 120

# Chạy kiểm thử độ bền & fault-injection Day 26 qua Mosquitto local
.\.venv\Scripts\python.exe -m scripts.run_d26_soak_and_fault_test --count 200

# Replay BIDMC CSV qua TV1 -> xuất hr_estimates cho TV4 (Days 22-25)
.\.venv\Scripts\python.exe -m scripts.replay_bidmc --input path/to/bidmc_signals.csv --record bidmc01 --output logs/hr_estimates_bidmc01.csv
```
