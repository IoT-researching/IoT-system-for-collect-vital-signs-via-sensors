# TV4 – Trả lời xác nhận tích hợp (gửi TV3, TV2, TV5)

Ngày: 06/12/2026 · Người trả lời: **TV4 (Database/Dashboard)** · Áp dụng cho nhánh `bao-dz`, thư mục `Dashboard/`

Tài liệu này trả lời các câu hỏi D15–D21 và 5 điểm chênh lệch so với lộ trình mà TV3 nêu khi đối chiếu code TV4.
Mọi quyết định bên dưới **đã được cập nhật vào code TV4** (mục 9). Các ô ghi **⟨TV4 điền⟩** là thông tin phụ thuộc máy
thật của TV4, chưa thể biết từ repo.

## 0. Tóm tắt quyết định

| # | Vấn đề | Quyết định |
|---|---|---|
| 1 | Dashboard lấy dữ liệu từ đâu | **Đọc trực tiếp SQL Server**; thêm `GET /health` của TV3 (tùy chọn) để hiện trạng thái backend |
| 2 | Loại DB | **Microsoft SQL Server** (pyodbc). SQLite chỉ để demo đơn máy; không dùng PostgreSQL |
| 3 | Khóa chống trùng | **`UNIQUE (device_id, boot_id, sequence)`** – đã thêm `boot_id` |
| 4 | `is_valid = false` | Vẫn lưu bản ghi, `hr = NULL`, `spo2 = NULL` (CSDL ép bằng `CHECK`) |
| 5 | Mảng `red`/`ir` | **Không lưu** vào `measurements`; có bảng `raw_packets` tùy chọn |
| 6 | `measured_at` khi chưa có NTP | **Đồng ý** TV3 tạm ghi `measured_at = received_at`; thêm cột `uptime_ms` |
| 7 | `signal_quality` | **Chấp nhận** map `0→good`, `1→no_signal`, `2→poor`; mã khác → `unknown` |
| 8 | Chu kỳ gửi | **4 giây**; `EXPECTED_INTERVAL_S = 4`, ngưỡng mất dữ liệu > 10 s |
| 9 | Ngưỡng online/stale/offline | online ≤ **10 s** · stale ≤ **30 s** · offline > **30 s** |
| 10 | Cờ cảnh báo | **Dashboard tự tính**; API không cần trả cờ |

## 1. Cách Dashboard lấy dữ liệu (D15, D17–D18)

**Quyết định: đọc trực tiếp SQL Server là đường chính; REST API của TV3 chỉ dùng cho `/health`.**

- Biểu đồ lịch sử, tô khoảng mất/không hợp lệ và bảng dữ liệu cần toàn bộ bản ghi trong khoảng thời gian; truy vấn SQL
  trực tiếp đơn giản và ít điểm hỏng hơn một lớp API trung gian. Cách này cũng đúng sơ đồ đã chốt ở Day 1
  (`Python Subscriber → SQL Server → Streamlit`).
- Nếu đặt `BACKEND_API_URL` trong `.env`, dashboard gọi `GET /health` mỗi 5 giây và hiện **"Backend API: hoạt động / không
  phản hồi"** ở thanh bên. Nhờ vậy khi dữ liệu ngừng về, nhóm phân biệt được *node ngừng gửi* với *backend ngừng chạy*.
  Dashboard **vẫn chạy bình thường khi API chết** vì không phụ thuộc vào nó.
- Các endpoint còn lại (mục 5) TV3 vẫn làm theo lộ trình D18–D20 để TV5 kiểm thử và để có đường dự phòng nếu sau này
  phải tách dashboard khỏi CSDL.

## 2. Database chính thức (D16–D17)

### 2.1 Loại DB và DDL

SQL Server. Chạy theo thứ tự (SSMS hoặc `sqlcmd`):

| Tình huống | Script |
|---|---|
| CSDL mới | `sql/01_create_schema.sql` → `03_reference_tables.sql` → `02_views_and_queries.sql` → `05_create_app_users.sql` |
| CSDL đã tạo bằng DDL cũ | `sql/04_migrate_to_boot_id.sql` (dòng cũ nhận `boot_id = 'legacy'`) rồi `02_views_and_queries.sql` |

### 2.2 Thông số kết nối

| Thông số | Giá trị |
|---|---|
| `SQL_SERVER` | ⟨TV4 điền: `<IP_MAY_TV4>,1433` hoặc `<TEN_MAY>\SQLEXPRESS`⟩ (TV3 và TV4 cùng máy thì `localhost,1433`) |
| Port | `1433` (TCP) |
| `SQL_DATABASE` | `HRSpO2Db` |
| ODBC Driver | **18** (`ODBC Driver 18 for SQL Server`) là mặc định. Driver 17 vẫn chạy: đặt `SQL_DRIVER=ODBC Driver 17 for SQL Server`. Mỗi máy cài đúng driver mình khai báo |
| Kiểu đăng nhập | **SQL Authentication**, hai tài khoản tách quyền: `hrspo2_writer` (TV3, đọc/ghi) và `hrspo2_reader` (TV4, chỉ đọc). Không dùng `sa`. Windows Auth chỉ khi TV3 và TV4 chạy cùng một máy |
| Mật khẩu | ⟨TV4 gửi riêng cho TV3, không commit lên GitHub; `.env` đã nằm trong `.gitignore`⟩ |

Chuỗi kết nối mẫu cho `MSSQL_CONNECTION_STRING` của TV3:

```
DRIVER={ODBC Driver 18 for SQL Server};SERVER=<IP_MAY_TV4>,1433;DATABASE=HRSpO2Db;UID=hrspo2_writer;PWD=<mat_khau>;TrustServerCertificate=yes;Connection Timeout=5;
```

Để máy khác kết nối được vào máy TV4: bật *SQL Server and Windows Authentication mode*, bật TCP/IP trong SQL Server
Configuration Manager, khởi động lại dịch vụ SQL Server, mở Windows Firewall cho TCP 1433 (nếu dùng instance đặt tên thì
thêm UDP 1434 cho SQL Browser).

## 3. Danh sách cột bảng `measurements` (bản tích hợp)

| Cột | Kiểu | Nguồn | Ghi chú |
|---|---|---|---|
| `id` | BIGINT IDENTITY | – | Khóa chính |
| `device_id` | NVARCHAR(50) | TV2 | FK tới `devices` |
| `boot_id` | NVARCHAR(16) NOT NULL | TV2 | Phiên khởi động (8 hex) |
| `sequence` | BIGINT NOT NULL | TV2 | Đặt lại khi `boot_id` đổi |
| `uptime_ms` | BIGINT NULL | TV2 | |
| `sim_case` | NVARCHAR(50) NULL | TV2 `case` | Chỉ kiểm thử; `case` là từ khóa SQL nên đổi tên |
| `heart_rate_bpm` | FLOAT NULL | TV1 `hr` | `0.0` hoặc không hợp lệ → **NULL**; CHECK 40–200 |
| `spo2_percent` | FLOAT NULL | TV1 `spo2` | Giá trị mô phỏng; không hợp lệ → **NULL**; CHECK 70–100 |
| `measurement_valid` | BIT NOT NULL | TV1 `is_valid` | |
| `error_code` | INT NULL | TV1 | 0 hợp lệ · 1 không có ngón tay · 2 nhiễu/lỗi khác |
| `signal_quality` | NVARCHAR(20) NOT NULL | TV3 suy ra | `good`/`fair`/`poor`/`no_signal`/`unknown`; mặc định `unknown` |
| `measured_at` | DATETIME2(3) NOT NULL | TV3 | Tạm `= received_at` (mục 7.2) |
| `received_at` | DATETIME2(3) NOT NULL | TV3/server | UTC; mặc định `SYSUTCDATETIME()` |

Tên cột giữ nguyên các cột đã có (`heart_rate_bpm`, `spo2_percent`, `measurement_valid`) để TV3 không phải đổi lại phần
ánh xạ; chỉ **thêm** `boot_id`, `uptime_ms`, `sim_case`. TV3 **bắt buộc** truyền `boot_id` (cột không có giá trị mặc định,
để không vô tình dồn mọi bản tin vào một phiên).

**Về mảng `red`/`ir`:** không lưu. Mỗi gói ≈ 6–8 KB JSON, tức khoảng 12–14 MB/giờ/node ở chu kỳ 4 s, trong khi dashboard
chỉ cần kết quả. Nếu TV5 cần gói thô để tái lập thì dùng bảng tùy chọn `raw_packets` (DDL đã soạn sẵn ở cuối
`01_create_schema.sql`, đang để chú thích) hoặc ghi log file phía TV3.

Cài đặt tham chiếu cho quy ước ghi: `hrdash/db.py` → `measurement_from_pipeline(raw, result)` và `insert_measurement()`.

## 4. Khóa UNIQUE và bản ghi không hợp lệ

- **Xác nhận:** khóa chống trùng là `(device_id, boot_id, sequence)` (`UQ_measurements_device_boot_seq`). Khóa cũ
  `(device_id, sequence)` đã bỏ vì sẽ gây lỗi 2627 và mất dữ liệu ngay sau khi ESP32 reboot.
- **Xác nhận:** khi `is_valid = false` vẫn **lưu** bản ghi với `heart_rate_bpm = NULL`, `spo2_percent = NULL`
  (dashboard dùng bản ghi này để hiện trạng thái invalid và tô khoảng không hợp lệ).
- TV1 trả `hr = 0.0`, `spo2 = 0.0` khi lỗi. TV3 **phải đổi sang `NULL`** trước khi ghi; nếu không, ràng buộc
  `CK_measurements_invalid_null` và `CK_measurements_hr` sẽ từ chối bản ghi.
- Khi gặp lỗi trùng khóa (2627), TV3 nên coi là *bản tin trùng* (đếm, ghi log) chứ không để chương trình dừng.

## 5. Hợp đồng API đề xuất (D17–D21)

Quy ước chung: tên trường **trùng tên cột CSDL** (không tạo thêm bộ tên thứ ba); thời gian là ISO-8601 UTC có hậu tố `Z`;
giá trị không có là `null` (không dùng 0). Dashboard hiện **không phụ thuộc** các endpoint này (trừ `/health`).

| Endpoint | Mục đích | Ngày |
|---|---|---|
| `GET /health` | Backend còn sống; CSDL và MQTT kết nối được không | D15 |
| `GET /api/v1/measurements/latest?device_id=` | Bản ghi mới nhất của một node | D18 |
| `GET /api/v1/measurements?device_id=&from=&to=&limit=&valid_only=` | Lịch sử tăng dần theo thời gian | D19 |
| `GET /api/v1/devices/status` | Trạng thái online/stale/offline từng node | D20 |

`GET /health`
```json
{"status": "ok", "db": "ok", "mqtt": "connected", "time_utc": "2026-12-06T10:30:00Z"}
```
(Trả HTTP 200 khi `status = ok`; lỗi CSDL thì HTTP 503. Dashboard chỉ cần mã 2xx.)

`GET /api/v1/measurements/latest`
```json
{
  "device_id": "esp32_tv2", "boot_id": "a1b2c3d4", "sequence": 125, "uptime_ms": 504000,
  "sim_case": "Clean 75 bpm",
  "measured_at": "2026-12-06T10:30:00.350Z", "received_at": "2026-12-06T10:30:00.350Z",
  "heart_rate_bpm": 74.8, "spo2_percent": 99.6,
  "signal_quality": "good", "measurement_valid": true, "error_code": 0
}
```
Bản ghi không hợp lệ: `"heart_rate_bpm": null, "spo2_percent": null, "measurement_valid": false, "error_code": 1,
"signal_quality": "no_signal"`. Thiết bị chưa có dữ liệu → HTTP 404.

`GET /api/v1/measurements` → `{"device_id": "...", "count": 2, "items": [ <bản ghi như trên>, ... ]}`;
`from`/`to` là ISO-8601 UTC, `limit` tối đa 5000, sắp xếp `measured_at, id` tăng dần; không có dữ liệu → `count: 0`,
`items: []` (HTTP 200).

`GET /api/v1/devices/status`
```json
{"items": [{"device_id": "esp32_tv2", "last_received_at": "2026-12-06T10:30:00.350Z", "age_seconds": 3,
            "status": "online", "last_boot_id": "a1b2c3d4", "last_sequence": 125}]}
```
`status` ∈ `online | stale | offline` theo đúng ngưỡng ở mục 6 (TV3 và TV4 dùng chung một bộ ngưỡng).

## 6. Ngưỡng trạng thái và cảnh báo (D20–D21)

**Ngưỡng online/stale/offline** (tuổi của bản tin cuối, tính theo `received_at`, chu kỳ gửi 4 s):

| Trạng thái | Điều kiện | Cơ sở |
|---|---|---|
| online | ≤ **10 s** | 2,5 chu kỳ: chịu được jitter và một lần chậm |
| stale | > 10 s đến ≤ **30 s** | mất khoảng 3–7 bản tin liên tiếp |
| offline | > **30 s** | mất hơn 7 bản tin; vượt cả thời gian chờ Wi-Fi 10 s của TV2 |

Có thể đổi bằng `ONLINE_MAX_AGE_S`, `STALE_MAX_AGE_S` trong `.env`; mặc định tự tính từ `EXPECTED_INTERVAL_S`.

**Cờ cảnh báo: TV4 tự tính trên giao diện, API không cần trả cờ.** Lý do: ngưỡng chỉ là ngưỡng demo, đặt một nơi
(`hrdash/config.py`) để không lệch giữa hai module. API chỉ cần trả dữ liệu thô (`measurement_valid`, `error_code`,
`signal_quality`, `status`). Cờ tổng hợp hiển thị trên dashboard:

| Cờ | Điều kiện |
|---|---|
| `offline` / `stale` | theo ngưỡng trên |
| `invalid` | số đo mới nhất `measurement_valid = false` |
| `critical` | SpO₂ (mô phỏng) < 90 % |
| `warning` | HR < 50 hoặc > 120 bpm; SpO₂ < 94 %; chất lượng `poor`/`no_signal` |
| `normal` | không vi phạm điều kiện nào ở trên |

**Ngưỡng demo đề xuất:** HR < 50 hoặc > 120 bpm; SpO₂ < 94 % (cảnh báo), < 90 % (nghiêm trọng). Đây là ngưỡng minh họa,
**không phải ngưỡng lâm sàng**; nhóm chốt chính thức ở D21 và đổi qua `ALERT_*` trong `.env`.

## 7. Năm điểm chênh lệch so với lộ trình – xác nhận từng điểm

### 7.1 Thêm `boot_id`, đổi khóa UNIQUE – **ĐỒNG Ý, đã sửa**
Thêm cột `boot_id`; khóa mới `(device_id, boot_id, sequence)`. Dashboard chỉ so sánh `sequence` trong **cùng** `boot_id`,
nên reboot không bị tính là mất gói; số lần khởi động lại được thống kê riêng trên tab Lịch sử.

### 7.2 `measured_at` khi chưa có NTP – **ĐỒNG Ý**
TV3 được phép ghi `measured_at = received_at` (UTC server) và thêm `uptime_ms` vào DB (đã thêm cột). Hệ quả cần biết:
- `measured_at` **chưa phản ánh thời điểm đo thật**; **không** dùng nó để tính latency truyền (TV5 chú ý). PDR vẫn tính được
  qua `sequence` trong từng `boot_id`.
- Khi ESP32 có NTP và gửi thời gian thật, TV3 chỉ cần ghi giá trị đó vào `measured_at`; không phải đổi schema.

### 7.3 `signal_quality` – **CHẤP NHẬN** map của TV3
`error_code` 0 → `good`, 1 → `no_signal`, 2 → `poor`; mã khác → `unknown` (cột mặc định `unknown`, có `CHECK` giá trị).
Lưu ý để báo cáo trung thực: đây là **chất lượng suy ra** từ mã lỗi, không phải phép đo độc lập (TV1 không xuất
quality), và `error_code = 2` gộp cả nhiễu lẫn lỗi dữ liệu. Dashboard ghi rõ điều này dưới các thẻ chỉ số.

### 7.4 Chu kỳ gửi 4 giây – **ĐÃ CHỈNH**
`EXPECTED_INTERVAL_S = 4` (mặc định mới trong `config.py`, `.env.example`, seed); `vw_gaps` đổi ngưỡng lên **> 10 s**
(2,5 × 4 s) hoặc nhảy `sequence` trong cùng `boot_id`. Dashboard không còn báo mất dữ liệu giả ở chu kỳ 4 s.

### 7.5 Kết nối SQL Server thật và cách dùng API – **ĐÃ TRẢ LỜI**
Xem mục 2.2 (thông số kết nối) và mục 1 (TV4 đọc trực tiếp SQL Server, chỉ dùng thêm `/health`).

## 8. Việc cần làm theo từng thành viên

| Người | Việc |
|---|---|
| **TV3** | Ghi thêm `boot_id`, `uptime_ms`, `sim_case`; đổi `hr/spo2 = 0.0` → `NULL` khi `is_valid = false`; map `signal_quality`; xử lý lỗi 2627 như bản tin trùng; cung cấp `GET /health` và 3 endpoint mục 5; đối chiếu tên cột với mục 3 |
| **TV2** | Chốt **một** quy ước bắt đầu `sequence`: tài liệu D8 ghi *bắt đầu từ 0* nhưng `sketch.ino` khởi tạo `sequence = 1` (CSDL chấp nhận cả hai, chỉ cần thống nhất); giữ `boot_id` 8 ký tự hex; khi có NTP thì thêm trường thời gian thật |
| **TV1** | Xác nhận `error_code` 0/1/2 là bộ mã cuối cùng (TV4 và TV3 đang dựa vào đó để suy ra `signal_quality`) |
| **TV5** | Lưu ý mục 7.2 khi tính latency; chạy `docs/D26_Checklist_kiem_tra_giao_dien.md` (25 mục, chưa thực thi) |
| **TV4** | Điền thông số máy thật ở mục 2.2, tạo tài khoản bằng `05_create_app_users.sql`, gửi mật khẩu riêng cho TV3 |

## 9. TV4 đã sửa gì trong code

| File | Thay đổi |
|---|---|
| `sql/01_create_schema.sql` | Thêm `boot_id`, `uptime_ms`, `sim_case`; khóa `UQ_measurements_device_boot_seq`; `signal_quality` mặc định `unknown` + `CHECK`; DDL `raw_packets` tùy chọn |
| `sql/02_views_and_queries.sql` | Ngưỡng 4 s (`vw_gaps` > 10 s, `vw_node_status` 10/30 s); xử lý theo `boot_id`; sắp xếp theo `id` |
| `sql/04_migrate_to_boot_id.sql` (mới) | Nâng cấp CSDL cũ |
| `sql/05_create_app_users.sql` (mới) | Tài khoản `hrspo2_writer` / `hrspo2_reader` |
| `hrdash/db.py` | Cột mới, khóa mới, `ERROR_CODE_TO_QUALITY`, `measurement_from_pipeline()`, `insert_measurement()` theo bộ ba |
| `hrdash/queries.py` | Chọn thêm cột mới; sắp xếp `measured_at, id` |
| `hrdash/logic.py` | `sequence` chỉ so sánh trong cùng `boot_id`; đếm khởi động lại; cờ tổng hợp `alert_level()` |
| `hrdash/config.py` | Chu kỳ 4 s; ngưỡng 10/30 s tính từ chu kỳ; `BACKEND_API_URL`; ghi chú nguồn `signal_quality` |
| `hrdash/backend.py` (mới) | Gọi `GET /health` |
| `app.py` | Cờ trạng thái, kịch bản mô phỏng, cột `boot_id`/`sim_case`, số lần khởi động lại, trạng thái backend |
| `tools/seed_demo_data.py` | Mô phỏng đúng luồng tích hợp, thêm kịch bản `reboot`, chu kỳ mặc định 4 s |
| `README.md`, `.env.example`, `docs/*` | Cập nhật theo các thay đổi trên |

## 10. Chưa kiểm chứng và giả định

- Gói nhận được **không có** `mssql_repo.py` và `app/api.py` của TV3; mục 3 và mục 5 là đề xuất của TV4, TV3 cần đối chiếu
  với code thật, đặc biệt tên cột đang dùng khi ghi.
- Code TV4 mới chỉ được kiểm tra cú pháp Python; **chưa chạy** dashboard, các script SQL hay kiểm thử tích hợp với máy
  SQL Server thật. Cần chạy thử trước khi nghiệm thu.
- Quy ước `signal_quality` là suy luận từ `error_code` (TV3 đánh dấu `PROPOSED`); TV4 chấp nhận để tích hợp được, chưa phải
  số đo chất lượng độc lập.
- Ngưỡng stale/offline và ngưỡng cảnh báo demo là đề xuất, cần cả nhóm chốt ở D20–D21.
